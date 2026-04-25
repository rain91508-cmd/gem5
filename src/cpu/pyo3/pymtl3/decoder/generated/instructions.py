# DO NOT EDIT
# This file was automatically generated from an ISA description:
#   riscv/isa/main.isa

from .bitfields import bits


class RiscvStaticInst:
    _src_regs = None
    _dest_regs = None
    _numSrcRegs = 0
    _numDestRegs = 0
    flags = {}
    mnemonic = ""

    def __init__(self, mnemonic, mach_inst, op_class="IntAluOp"):
        self.mnemonic = mnemonic
        self.mach_inst = mach_inst
        self.op_class = op_class
        self._src_regs = []
        self._dest_regs = []
        self.flags = {}

    def src_reg_idx(self, idx):
        return self._src_regs[idx] if idx < len(self._src_regs) else None

    def dest_reg_idx(self, idx):
        return self._dest_regs[idx] if idx < len(self._dest_regs) else None

    def execute(self, xc, trace_data=None):
        raise NotImplementedError

    def generate_disassembly(self, pc, symtab=None):
        return self.mnemonic


class RegOp(RiscvStaticInst):
    pass


class ImmOp_int64_t(RiscvStaticInst):
    imm = 0

    def __init__(self, mnemonic, mach_inst, op_class="IntAluOp"):
        super().__init__(mnemonic, mach_inst, op_class)
        self.imm = 0


class ImmOp_uint64_t(RiscvStaticInst):
    imm = 0

    def __init__(self, mnemonic, mach_inst, op_class="IntAluOp"):
        super().__init__(mnemonic, mach_inst, op_class)
        self.imm = 0


class SystemOp(RiscvStaticInst):
    pass


class CSROp(RiscvStaticInst):
    csr = 0

    def __init__(self, mnemonic, mach_inst, op_class="IntAluOp"):
        super().__init__(mnemonic, mach_inst, op_class)
        self.csr = 0


class CompRegOp(RiscvStaticInst):
    pass


class BSOp(RiscvStaticInst):
    bs = 0

    def __init__(self, mnemonic, mach_inst, op_class="IntAluOp"):
        super().__init__(mnemonic, mach_inst, op_class)
        self.bs = 0


class PseudoOp(RiscvStaticInst):
    pass


class Load(RiscvStaticInst):
    mem_access_flags = 0

    def __init__(self, mnemonic, mach_inst, op_class="MemReadOp"):
        super().__init__(mnemonic, mach_inst, op_class)
        self.mem_access_flags = 0

    def initiate_acc(self, xc, trace_data=None):
        raise NotImplementedError

    def complete_acc(self, pkt, xc, trace_data=None):
        raise NotImplementedError


class Store(RiscvStaticInst):
    mem_access_flags = 0

    def __init__(self, mnemonic, mach_inst, op_class="MemWriteOp"):
        super().__init__(mnemonic, mach_inst, op_class)
        self.mem_access_flags = 0

    def initiate_acc(self, xc, trace_data=None):
        raise NotImplementedError

    def complete_acc(self, pkt, xc, trace_data=None):
        raise NotImplementedError


class AtomicMemOp(RiscvStaticInst):
    pass


class ImmOp_int32_t(RiscvStaticInst):
    imm = 0

    def __init__(self, mnemonic, mach_inst, op_class="IntAluOp"):
        super().__init__(mnemonic, mach_inst, op_class)
        self.imm = 0


class CmMacroInst(RiscvStaticInst):
    pass


class Unknown(RiscvStaticInst):
    def __init__(self, mach_inst):
        super().__init__("unknown", mach_inst)

    def execute(self, xc, trace_data=None):
        return None


def rvSext(val):
    if val & (1 << 63):
        return val - (1 << 64)
    return val


def rvZext(val):
    return val & 0xFFFFFFFFFFFFFFFF


def check_fp_enable_fault(xc):
    return None


# DO NOT EDIT
# This file was automatically generated from an ISA description:
#   riscv/isa/main.isa

RVTYPE = lambda mach_inst: mach_inst.rv_type
ENABLE_ZCD = lambda mach_inst: mach_inst.enable_zcd
QUADRANT = lambda mach_inst: bits(mach_inst, 1, 0)
OPCODE5 = lambda mach_inst: bits(mach_inst, 6, 2)
ALL = lambda mach_inst: bits(mach_inst, 31, 0)
RD = lambda mach_inst: bits(mach_inst, 11, 7)
FUNCT3 = lambda mach_inst: bits(mach_inst, 14, 12)
RS1 = lambda mach_inst: bits(mach_inst, 19, 15)
RS2 = lambda mach_inst: bits(mach_inst, 24, 20)
FUNCT7 = lambda mach_inst: bits(mach_inst, 31, 25)
SRTYPE = lambda mach_inst: bits(mach_inst, 30, 30)
SHAMT5 = lambda mach_inst: bits(mach_inst, 24, 20)
SHAMT6 = lambda mach_inst: bits(mach_inst, 25, 20)
SHAMT6BIT5 = lambda mach_inst: bits(mach_inst, 25, 25)
IMM12 = lambda mach_inst: bits(mach_inst, 31, 20)
SUCC = lambda mach_inst: bits(mach_inst, 23, 20)
PRED = lambda mach_inst: bits(mach_inst, 27, 24)
IMM5 = lambda mach_inst: bits(mach_inst, 11, 7)
IMM7 = lambda mach_inst: bits(mach_inst, 31, 25)
IMM20 = lambda mach_inst: bits(mach_inst, 31, 12)
BIMM12BIT11 = lambda mach_inst: bits(mach_inst, 7, 7)
BIMM12BITS4TO1 = lambda mach_inst: bits(mach_inst, 11, 8)
BIMM12BITS10TO5 = lambda mach_inst: bits(mach_inst, 30, 25)
IMMSIGN = lambda mach_inst: bits(mach_inst, 31, 31)
UJIMMBITS10TO1 = lambda mach_inst: bits(mach_inst, 30, 21)
UJIMMBIT11 = lambda mach_inst: bits(mach_inst, 20, 20)
UJIMMBITS19TO12 = lambda mach_inst: bits(mach_inst, 19, 12)
FUNCT12 = lambda mach_inst: bits(mach_inst, 31, 20)
CSRIMM = lambda mach_inst: bits(mach_inst, 19, 15)
FD = lambda mach_inst: bits(mach_inst, 11, 7)
FS1 = lambda mach_inst: bits(mach_inst, 19, 15)
FS2 = lambda mach_inst: bits(mach_inst, 24, 20)
FS3 = lambda mach_inst: bits(mach_inst, 31, 27)
ROUND_MODE = lambda mach_inst: bits(mach_inst, 14, 12)
CONV_SGN = lambda mach_inst: bits(mach_inst, 24, 20)
FUNCT2 = lambda mach_inst: bits(mach_inst, 26, 25)
AMOFUNCT = lambda mach_inst: bits(mach_inst, 31, 27)
AQ = lambda mach_inst: bits(mach_inst, 26, 26)
RL = lambda mach_inst: bits(mach_inst, 25, 25)
COPCODE = lambda mach_inst: bits(mach_inst, 15, 13)
CFUNCT6LOW3 = lambda mach_inst: bits(mach_inst, 12, 10)
CFUNCT1 = lambda mach_inst: bits(mach_inst, 12, 12)
CFUNCT1BIT6 = lambda mach_inst: bits(mach_inst, 6, 6)
CFUNCT2HIGH = lambda mach_inst: bits(mach_inst, 11, 10)
CFUNCT2LOW = lambda mach_inst: bits(mach_inst, 6, 5)
CFUNCT2MID = lambda mach_inst: bits(mach_inst, 9, 8)
JTINDEX5TO7 = lambda mach_inst: bits(mach_inst, 9, 7)
RC1 = lambda mach_inst: bits(mach_inst, 11, 7)
RC2 = lambda mach_inst: bits(mach_inst, 6, 2)
RP1 = lambda mach_inst: bits(mach_inst, 9, 7)
RP2 = lambda mach_inst: bits(mach_inst, 4, 2)
R1S = lambda mach_inst: bits(mach_inst, 9, 7)
R2S = lambda mach_inst: bits(mach_inst, 4, 2)
FC1 = lambda mach_inst: bits(mach_inst, 11, 7)
FC2 = lambda mach_inst: bits(mach_inst, 6, 2)
FP2 = lambda mach_inst: bits(mach_inst, 4, 2)
CJUMPIMM = lambda mach_inst: bits(mach_inst, 12, 2)
CJUMPIMM3TO1 = lambda mach_inst: bits(mach_inst, 5, 3)
CJUMPIMM4TO4 = lambda mach_inst: bits(mach_inst, 11, 11)
CJUMPIMM5TO5 = lambda mach_inst: bits(mach_inst, 2, 2)
CJUMPIMM6TO6 = lambda mach_inst: bits(mach_inst, 7, 7)
CJUMPIMM7TO7 = lambda mach_inst: bits(mach_inst, 6, 6)
CJUMPIMM9TO8 = lambda mach_inst: bits(mach_inst, 10, 9)
CJUMPIMM10TO10 = lambda mach_inst: bits(mach_inst, 8, 8)
CJUMPIMMSIGN = lambda mach_inst: bits(mach_inst, 12, 12)
CIMM8 = lambda mach_inst: bits(mach_inst, 12, 5)
CIMM6 = lambda mach_inst: bits(mach_inst, 12, 7)
CIMM5 = lambda mach_inst: bits(mach_inst, 6, 2)
CIMM3 = lambda mach_inst: bits(mach_inst, 12, 10)
CIMM2 = lambda mach_inst: bits(mach_inst, 6, 5)
CIMM1 = lambda mach_inst: bits(mach_inst, 12, 12)
M5FUNC = lambda mach_inst: bits(mach_inst, 31, 25)
BIT24 = lambda mach_inst: bits(mach_inst, 24, 24)
BIT25 = lambda mach_inst: bits(mach_inst, 25, 25)
RNUM = lambda mach_inst: bits(mach_inst, 23, 20)
KFUNCT5 = lambda mach_inst: bits(mach_inst, 29, 25)
BS = lambda mach_inst: bits(mach_inst, 31, 30)
VFUNCT6 = lambda mach_inst: mach_inst.vfunct6
VFUNCT5 = lambda mach_inst: mach_inst.vfunct5
VFUNCT3 = lambda mach_inst: mach_inst.vfunct3
VFUNCT2 = lambda mach_inst: mach_inst.vfunct2
VS3 = lambda mach_inst: mach_inst.vs3
VS2 = lambda mach_inst: mach_inst.vs2
VS1 = lambda mach_inst: mach_inst.vs1
VD = lambda mach_inst: mach_inst.vd
NF = lambda mach_inst: mach_inst.nf
MEW = lambda mach_inst: mach_inst.mew
MOP = lambda mach_inst: mach_inst.mop
VM = lambda mach_inst: mach_inst.vm
LUMOP = lambda mach_inst: mach_inst.lumop
SUMOP = lambda mach_inst: mach_inst.sumop
WIDTH = lambda mach_inst: mach_inst.width
BIT31 = lambda mach_inst: mach_inst.bit31
BIT30 = lambda mach_inst: mach_inst.bit30
SIMM5 = lambda mach_inst: mach_inst.uimm_vsetivli
SIMM3 = lambda mach_inst: mach_inst.simm3
BIT26 = lambda mach_inst: bits(mach_inst, 26, 26)


class C_addi4spn(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_addi4spn"


# CompressedLoad::c_fld(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Fp2_bits = Mem;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})
class C_fld(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))


# CompressedLoad::c_lw(['\n                offset = CIMM2<1:1> << 2 |\n                         CIMM3 << 3 |\n                         CIMM2<0:0> << 6;\n            ', '\n                Rp2_sd = Mem_sw;\n            ', '\n                EA = rvSext(Rp1 + offset);\n            '],{})
class C_lw(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# CompressedLoad::c_flw(['\n                    offset = CIMM2<1:1> << 2 |\n                             CIMM3 << 3 |\n                             CIMM2<0:0> << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd = freg(f32(Mem_uw));\n                    Fp2_bits = fd.v;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})
class C_flw(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# CompressedLoad::c_ld(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    Rp2_sd = Mem_sd;\n                ', '\n                    EA = Rp1 + offset;\n                '],{})
class C_ld(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))


# CompressedLoad::c_lbu(['\n                    offset = (CIMM2<0:0> << 1) | CIMM2<1:1>;\n                ', '\n                    Rp2 = Mem_ub;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})
class C_lbu(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# CompressedLoad::c_lhu(['\n                        offset = CIMM2<0:0> << 1;\n                    ', '\n                        Rp2 = Mem_uh;\n                    ', '\n                        EA = rvSext(Rp1 + offset);\n                    '],{})
class C_lhu(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# CompressedLoad::c_lh(['\n                        offset = CIMM2<0:0> << 1;\n                    ', '\n                        Rp2_sd = Mem_sh;\n                    ', '\n                        EA = rvSext(Rp1 + offset);\n                    '],{})
class C_lh(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))


# CompressedStore::c_sb(['\n                    offset = (CIMM2<0:0> << 1) | CIMM2<1:1>;\n                ', '\n                    Mem_ub = Rp2_ub;\n                '],{'ea_code': '\n                    EA = rvSext(Rp1 + offset);\n                '})
class C_sb(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# CompressedStore::c_sh(['\n                    offset = (CIMM2<0:0> << 1);\n                ', '\n                    Mem_uh = Rp2_uh;\n                '],{'ea_code': '\n                    EA = rvSext(Rp1 + offset);\n                '})
class C_sh(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))


# CompressedStore::c_fsd(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Mem = Fp2_bits;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})
class C_fsd(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))


# CompressedStore::c_sw(['\n                offset = CIMM2<1:1> << 2 |\n                         CIMM3 << 3 |\n                         CIMM2<0:0> << 6;\n            ', '\n                Mem_uw = Rp2_uw;\n            '],{'ea_code': '\n                EA = rvSext(Rp1 + offset);\n            '})
class C_sw(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# CompressedStore::c_fsw(['\n                    offset = CIMM2<1:1> << 2 |\n                             CIMM3 << 3 |\n                             CIMM2<0:0> << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uw = unboxF32(boxF32(Fp2_bits));\n                ', '\n                    EA = rvSext(Rp1_uw + offset);\n                '],{})
class C_fsw(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# CompressedStore::c_sd(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    Mem_ud = Rp2_ud;\n                ', '\n                    EA = Rp1 + offset;\n                '],{})
class C_sd(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# CIOp::c_addi((['\n            imm = sext_6(CIMM5 | (CIMM1 << 5));\n        ', '\n            if ((RC1 == 0) != (imm == 0)) {\n                if (RC1 == 0) {\n                    // imm != 0 is HINT\n                } else {\n                    // imm == 0 is HINT\n                }\n            }\n            Rc1_sd = rvSext(Rc1_sd + imm);\n        '], {}))
class C_addi(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_addi"


# CJOp::c_jal((['\n                ra = rvSext(NPC);\n                NPC = rvSext(PC + imm);\n            ', 'IsDirectControl', 'IsUncondControl', 'IsCall'], {}))
class C_jal(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, branch_pc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_jal"


class C_addiw(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_addiw"


# Unknown::unknown(([], {}))


# CIOp::c_li((['\n            imm = sext_6(CIMM5 | (CIMM1 << 5));\n        ', '\n            // RC1 == 0 is HINT\n            Rc1_sd = imm;\n        '], {}))
class C_li(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_li"


class C_addi16sp(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_addi16sp"


class C_lui(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_lui"


class C_srli(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_srli"


class C_srai(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_srai"


# CIOp::c_andi(['\n                    imm = CIMM5;\n                    if (CIMM1 > 0)\n                        imm |= ~((uint64_t)0x1F);\n                ', '\n                    Rp1 = rvSext(Rp1 & imm);\n                ', 'uint64_t'],{})
class C_andi(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_andi"


# CompressedROp::c_sub(['\n                            Rp1 = rvSext(Rp1 - Rp2);\n                        '],{})
class C_sub(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_sub"


# CompressedROp::c_xor(['\n                            Rp1 = rvSext(Rp1 ^ Rp2);\n                        '],{})
class C_xor(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_xor"


# CompressedROp::c_or(['\n                            Rp1 = rvSext(Rp1 | Rp2);\n                        '],{})
class C_or(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_or"


# CompressedROp::c_and(['\n                            Rp1 = rvSext(Rp1 & Rp2);\n                        '],{})
class C_and(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_and"


# Unknown::unknown(([], {}))


# CompressedROp::c_subw(['\n                                Rp1_sd = (int32_t)Rp1_sd - Rp2_sw;\n                            '],{})
class C_subw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_subw"


# Unknown::unknown(([], {}))


# CompressedROp::c_addw(['\n                                Rp1_sd = (int32_t)Rp1_sd + Rp2_sw;\n                            '],{})
class C_addw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_addw"


# Unknown::unknown(([], {}))


# CompressedROp::c_mul(['\n                            Rp1_sd = rvSext(Rp1_sd * Rp2_sd);\n                        ', 'IntMultOp'],{})
class C_mul(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_mul"


# CompressedROp::c_zext_b(['\n                                Rp1 = Rp1 & 0xFFULL;\n                            '],{})
class C_zext_b(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_zext_b"


# CompressedROp::c_sext_b(['\n                                Rp1 = sext_8(Rp1 & 0xFFULL);\n                            '],{})
class C_sext_b(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_sext_b"


# CompressedROp::c_zext_h(['\n                                Rp1 = Rp1 & 0xFFFFULL;\n                            '],{})
class C_zext_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_zext_h"


# CompressedROp::c_sext_h(['\n                                Rp1 = sext_16(Rp1 & 0xFFFFULL);\n                            '],{})
class C_sext_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_sext_h"


# CompressedROp::c_zext_w(['\n                                    Rp1 = bits(Rp1, 31, 0);\n                                '],{})
class C_zext_w(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_zext_w"


# Unknown::unknown(([], {}))


# CompressedROp::c_not(['\n                                Rp1 = ~Rp1;\n                            '],{})
class C_not(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_not"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# CJOp::c_j((['\n            NPC = rvSext(PC + imm);\n        ', 'IsDirectControl', 'IsUncondControl'], {}))
class C_j(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, branch_pc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_j"


# CBOp::c_beqz(['\n                if (rvSext(Rp1) == 0)\n                    NPC = rvSext(PC + imm);\n                else\n                    NPC = NPC;\n            ', 'IsDirectControl', 'IsCondControl'],{})
class C_beqz(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, branch_pc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_beqz"


# CBOp::c_bnez(['\n                if (rvSext(Rp1) != 0)\n                    NPC = rvSext(PC + imm);\n                else\n                    NPC = NPC;\n            ', 'IsDirectControl', 'IsCondControl'],{})
class C_bnez(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, branch_pc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_bnez"


# Unknown::unknown(([], {}))


class C_slli(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_slli"


# CompressedLoad::c_fldsp(['\n                    offset = CIMM5<4:3> << 3 |\n                             CIMM1 << 5 |\n                             CIMM5<2:0> << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Fc1_bits = Mem;\n                ', '\n                    EA = rvSext(sp + offset);\n                '],{})
class C_fldsp(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))


class C_lwsp(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# CompressedLoad::c_flwsp(['\n                    offset = CIMM5<4:2> << 2 |\n                             CIMM1 << 5 |\n                             CIMM5<1:0> << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f32(Mem_uw));\n                    Fc1_bits = fd.v;\n                ', '\n                    EA = rvSext(sp_uw + offset);\n                '],{})
class C_flwsp(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


class C_ldsp(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))


class C_jr(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, tc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_jr"


# CROp::c_mv((['\n                    // RC1 == 0 is HINT\n                    Rc1 = rvSext(Rc2);\n                '], {}))
class C_mv(CompRegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_mv"


class C_ebreak(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_ebreak"


# CJump::c_jalr((['\n                        ra = rvSext(NPC);\n                        NPC = rvSext(Rc1 & (~0x1));\n                    ', 'IsIndirectControl', 'IsUncondControl', 'IsCall'], {}))
class C_jalr(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, tc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_jalr"


# CompressedROp::c_add((['\n                    // RC1 == 0 is HINT\n                    Rc1_sd = rvSext(Rc1_sd + Rc2_sd);\n                '], {}))
class C_add(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "c_add"


# Unknown::unknown(([], {}))


# CmJalt::cm_jt((['\n                            NPC = rvSext((base + imm) & (~0x1));\n                        ', 'IsIndirectControl', 'IsUncondControl'], {}))
class Cm_jt(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, tc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "cm_jt"


# CmJalt::cm_jalt((['\n                            ra = rvSext(NPC);\n                            NPC = rvSext((base + imm) & (~0x1));\n                        ', 'IsIndirectControl', 'IsUncondControl', 'IsCall'], {}))
class Cm_jalt(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, tc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "cm_jalt"


# CmMvsa01::cm_mvsa01(([], {}))

# CPP: class Cm_mvsa01 : public RiscvMacroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_mvsa01(ExtMachInst mach_inst)
# CPP: protected:
# CPP:         using RiscvMacroInst::RiscvMacroInst
# CPP:         std::string generateDisassembly(
# CPP:             Addr pc, const loader::SymbolTable *symtab) const override
# CPP:     }
# CPP: class Cm_mvsa01MvMicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_mvsa01MvMicroInst(ExtMachInst mach_inst, RegId push_reg, RegId pop_reg)
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP:     }
# CmMva01s::cm_mva01s(([], {}))

# CPP: class Cm_mva01s : public RiscvMacroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_mva01s(ExtMachInst mach_inst)
# CPP: protected:
# CPP:         using RiscvMacroInst::RiscvMacroInst
# CPP:         std::string generateDisassembly(
# CPP:             Addr pc, const loader::SymbolTable *symtab) const override
# CPP:     }
# CPP: class Cm_mva01sMvMicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_mva01sMvMicroInst(ExtMachInst mach_inst, RegId push_reg, RegId pop_reg)
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP:     }
# Unknown::unknown(([], {}))


# CmPush::cm_push(([], {}))
class Cm_push(CmMacroInst):
    def __init__(self, mach_inst):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "cm_push"


# CPP: class Cm_push32MicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_push32MicroInst(ExtMachInst mach_inst, RegId push_reg, int64_t offset)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault initiateAcc(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault completeAcc(
# CPP:             Packet *, ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP: private:
# reg_idx arrays: 2 src, 0 dest
# CPP:         int64_t offset
# CPP:         Request::Flags memAccessFlags
# CPP:     }
# CPP: class Cm_push64MicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_push64MicroInst(ExtMachInst mach_inst, RegId push_reg, int64_t offset)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault initiateAcc(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault completeAcc(
# CPP:             Packet *, ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP: private:
# reg_idx arrays: 2 src, 0 dest
# CPP:         int64_t offset
# CPP:         Request::Flags memAccessFlags
# CPP:     }
# CPP: class Cm_pushSpAdjMicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_pushSpAdjMicroInst(ExtMachInst mach_inst, int64_t adj)
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP:         int64_t adj
# CPP:     }
# CmPop::cm_pop(([], {}))
class Cm_pop(CmMacroInst):
    def __init__(self, mach_inst):
        pass

    def branch_target(self, tc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "cm_pop"


# CPP: class Cm_pop32MicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_pop32MicroInst(ExtMachInst mach_inst, RegId pop_reg, int64_t offset)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault initiateAcc(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault completeAcc(
# CPP:             Packet *, ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP:         int64_t offset
# CPP:         Request::Flags memAccessFlags
# CPP:     }
# CPP: class Cm_pop64MicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_pop64MicroInst(ExtMachInst mach_inst, RegId pop_reg, int64_t offset)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault initiateAcc(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault completeAcc(
# CPP:             Packet *, ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP:         int64_t offset
# CPP:         Request::Flags memAccessFlags
# CPP:     }
# CPP: class Cm_popSpAdjMicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_popSpAdjMicroInst(ExtMachInst mach_inst, int64_t adj)
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP:         int64_t adj
# CPP:     }
# Unknown::unknown(([], {}))


# CmPop::cm_popretz(([], {'is_ret': 'True', 'has_a0': 'True'}))
class Cm_popretz(CmMacroInst):
    def __init__(self, mach_inst):
        pass

    def branch_target(self, tc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "cm_popretz"


# CPP: class Cm_popretz32MicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_popretz32MicroInst(ExtMachInst mach_inst, RegId pop_reg, int64_t offset)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault initiateAcc(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault completeAcc(
# CPP:             Packet *, ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP:         int64_t offset
# CPP:         Request::Flags memAccessFlags
# CPP:     }
# CPP: class Cm_popretz64MicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_popretz64MicroInst(ExtMachInst mach_inst, RegId pop_reg, int64_t offset)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault initiateAcc(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault completeAcc(
# CPP:             Packet *, ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP:         int64_t offset
# CPP:         Request::Flags memAccessFlags
# CPP:     }
# CPP: class Cm_popretzSpAdjMicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_popretzSpAdjMicroInst(ExtMachInst mach_inst, int64_t adj)
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP:         int64_t adj
# CPP:     }
# CPP: class Cm_popretzMvMicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_popretzMvMicroInst(ExtMachInst mach_inst, RegId push_reg, RegId pop_reg)
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP:     }
# CPP: class Cm_popretzRetMicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         /// Constructor.
# CPP:         Cm_popretzRetMicroInst(ExtMachInst mach_inst)
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         std::string
# CPP:         generateDisassembly(
# CPP:                 Addr pc, const loader::SymbolTable *symtab) const override
# CPP:         std::unique_ptr_PCStateBase branchTarget(
# CPP:                 ThreadContext *tc) const override
# CPP:         using StaticInst::branchTarget
# CPP: private:
# reg_idx arrays: 1 src, 0 dest
# CPP:     }
# CmPop::cm_popret(([], {'is_ret': 'True'}))
class Cm_popret(CmMacroInst):
    def __init__(self, mach_inst):
        pass

    def branch_target(self, tc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "cm_popret"


# CPP: class Cm_popret32MicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_popret32MicroInst(ExtMachInst mach_inst, RegId pop_reg, int64_t offset)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault initiateAcc(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault completeAcc(
# CPP:             Packet *, ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP:         int64_t offset
# CPP:         Request::Flags memAccessFlags
# CPP:     }
# CPP: class Cm_popret64MicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_popret64MicroInst(ExtMachInst mach_inst, RegId pop_reg, int64_t offset)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault initiateAcc(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault completeAcc(
# CPP:             Packet *, ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP:         int64_t offset
# CPP:         Request::Flags memAccessFlags
# CPP:     }
# CPP: class Cm_popretSpAdjMicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         Cm_popretSpAdjMicroInst(ExtMachInst mach_inst, int64_t adj)
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         std::string generateDisassembly(
# CPP:             Addr, const loader::SymbolTable *) const override
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP:         int64_t adj
# CPP:     }
# CPP: class Cm_popretRetMicroInst : public RiscvMicroInst
# CPP:     {
# CPP: public:
# CPP:         /// Constructor.
# CPP:         Cm_popretRetMicroInst(ExtMachInst mach_inst)
# CPP: protected:
# CPP:         using RiscvMicroInst::RiscvMicroInst
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         std::string
# CPP:         generateDisassembly(
# CPP:                 Addr pc, const loader::SymbolTable *symtab) const override
# CPP:         std::unique_ptr_PCStateBase branchTarget(
# CPP:                 ThreadContext *tc) const override
# CPP:         using StaticInst::branchTarget
# CPP: private:
# reg_idx arrays: 1 src, 0 dest
# CPP:     }
# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# CompressedStore::c_fsdsp(['\n                    offset = CIMM6<5:3> << 3 |\n                             CIMM6<2:0> << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Mem_ud = Fc2_bits;\n                ', '\n                    EA = rvSext(sp + offset);\n                '],{})
class C_fsdsp(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))


# CompressedStore::c_swsp(['\n                offset = CIMM6<5:2> << 2 |\n                         CIMM6<1:0> << 6;\n            ', '\n                Mem_uw = Rc2_uw;\n            ', '\n                EA = rvSext(sp + offset);\n            '],{})
class C_swsp(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# CompressedStore::c_fswsp(['\n                    offset = CIMM6<5:2> << 2 |\n                             CIMM6<1:0> << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uw = unboxF32(boxF32(Fc2_bits));\n                ', '\n                    EA = rvSext(sp_uw + offset);\n                '],{})
class C_fswsp(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# CompressedStore::c_sdsp(['\n                    offset = CIMM6<5:3> << 3 |\n                             CIMM6<2:0> << 6;\n                ', '\n                    Mem = Rc2;\n                ', '\n                    EA = sp + offset;\n                '],{})
class C_sdsp(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# Load::lb(['\n                    Rd_sd = Mem_sb;\n                '],{})
class Lb(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Load::lh(['\n                    Rd_sd = Mem_sh;\n                '],{})
class Lh(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Load::lw(['\n                    Rd_sd = Mem_sw;\n                '],{})
class Lw(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Load::ld(['\n                        Rd_sd = Mem_sd;\n                    '],{})
class Ld(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))


# Load::lbu(['\n                    Rd = Mem_ub;\n                '],{})
class Lbu(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Load::lhu(['\n                    Rd = Mem_uh;\n                '],{})
class Lhu(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Load::lwu(['\n                        Rd = Mem_uw;\n                    '],{})
class Lwu(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# Load::flh(['\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f16(Mem_uh));\n                    Fd_bits = fd.v;\n                '],{'inst_flags': 'FloatMemReadOp'})
class Flh(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Load::flw(['\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f32(Mem_uw));\n                    Fd_bits = fd.v;\n                '],{'inst_flags': 'FloatMemReadOp'})
class Flw(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Load::fld(['\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f64(Mem));\n                    Fd_bits = fd.v;\n                '],{'inst_flags': 'FloatMemReadOp'})
class Fld(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# VleOp::vle8_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))


# VlSegOp::vlseg2e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg3e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg4e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg5e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg6e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg7e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg8e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlWholeOp::vl1re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl2re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl4re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl8re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# Unknown::unknown(([], {}))

# VlmOp::vlm_v((['\n                        Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                    '], {'inst_flags': 'SimdUnitStrideMaskLoadOp'}))


# VleOp::vle8ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))


# VlSegOp::vlseg2e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg3e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg4e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg5e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg6e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg7e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg8e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VlIndexOp::vluxei8_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# VlStrideOp::vlse8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})


# VlStrideOp::vlsseg2e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg3e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg4e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg5e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg6e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg7e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg8e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlIndexOp::vloxei8_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# Unknown::unknown(([], {}))

# VleOp::vle16_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))


# VlSegOp::vlseg2e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg3e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg4e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg5e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg6e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg7e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg8e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlWholeOp::vl1re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl2re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl4re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl8re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# Unknown::unknown(([], {}))

# VleOp::vle16ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))


# VlSegOp::vlseg2e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg3e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg4e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg5e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg6e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg7e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg8e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VlIndexOp::vluxei16_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# VlStrideOp::vlse16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})


# VlStrideOp::vlsseg2e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg3e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg4e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg5e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg6e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg7e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg8e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlIndexOp::vloxei16_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# Unknown::unknown(([], {}))

# VleOp::vle32_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))


# VlSegOp::vlseg2e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg3e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg4e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg5e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg6e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg7e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg8e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlWholeOp::vl1re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl2re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl4re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl8re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# Unknown::unknown(([], {}))

# VleOp::vle32ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))


# VlSegOp::vlseg2e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg3e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg4e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg5e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg6e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg7e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg8e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VlIndexOp::vluxei32_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# VlStrideOp::vlse32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})


# VlStrideOp::vlsseg2e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg3e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg4e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg5e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg6e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg7e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg8e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlIndexOp::vloxei32_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# Unknown::unknown(([], {}))

# VleOp::vle64_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))


# VlSegOp::vlseg2e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg3e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg4e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg5e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg6e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg7e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg8e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlWholeOp::vl1re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl2re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl4re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl8re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# Unknown::unknown(([], {}))

# VleOp::vle64ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))


# VlSegOp::vlseg2e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg3e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg4e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg5e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg6e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg7e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg8e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VlIndexOp::vluxei64_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# VlStrideOp::vlse64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})


# VlStrideOp::vlsseg2e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg3e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg4e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg5e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg6e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg7e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg8e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlIndexOp::vloxei64_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# FenceOp::fence(['\n                ', 'uint64_t', 'IsReadBarrier', 'IsWriteBarrier', 'No_OpClass'],{})
class Fence(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fence"


# FenceOp::fence_i(['\n                ', 'uint64_t', 'IsNonSpeculative', 'IsSerializeAfter', 'IsSquashAfter', 'No_OpClass'],{})
class Fence_i(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fence_i"


class Cbo_inval(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


class Cbo_clean(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


class Cbo_flush(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


class Cbo_zero(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


class Slli(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "slli"


# IOp::zip(['\n                            Rd_sw = _rvk_emu_zip_32(Rs1_sw);\n                        '],{'imm_code': ' imm = SHAMT5; '})
class Zip(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "zip"


# Unknown::unknown(([], {}))


# IOp::sha256sum0(['\n                            Rd_sw = _rvk_emu_sha256sum0(Rs1_sw);\n                        '],{})
class Sha256sum0(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sha256sum0"


# IOp::sha256sum1(['\n                            Rd_sw = _rvk_emu_sha256sum1(Rs1_sw);\n                        '],{})
class Sha256sum1(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sha256sum1"


# IOp::sha256sig0(['\n                            Rd_sw = _rvk_emu_sha256sig0(Rs1_sw);\n                        '],{})
class Sha256sig0(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sha256sig0"


# IOp::sha256sig1(['\n                            Rd_sw = _rvk_emu_sha256sig1(Rs1_sw);\n                        '],{})
class Sha256sig1(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sha256sig1"


# IOp::sha512sum0(['\n                                Rd_sd = _rvk_emu_sha512sum0(Rs1_sd);\n                            '],{})
class Sha512sum0(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sha512sum0"


# Unknown::unknown(([], {}))


# IOp::sha512sum1(['\n                                Rd_sd = _rvk_emu_sha512sum1(Rs1_sd);\n                            '],{})
class Sha512sum1(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sha512sum1"


# Unknown::unknown(([], {}))


# IOp::sha512sig0(['\n                                Rd_sd = _rvk_emu_sha512sig0(Rs1_sd);\n                            '],{})
class Sha512sig0(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sha512sig0"


# Unknown::unknown(([], {}))


# IOp::sha512sig1(['\n                                Rd_sd = _rvk_emu_sha512sig1(Rs1_sd);\n                            '],{})
class Sha512sig1(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sha512sig1"


# Unknown::unknown(([], {}))


# IOp::sm3p0(['\n                            Rd_sw = _rvk_emu_sm3p0(Rs1_sw);\n                        '],{})
class Sm3p0(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sm3p0"


# IOp::sm3p1(['\n                            Rd_sw = _rvk_emu_sm3p1(Rs1_sw);\n                        '],{})
class Sm3p1(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sm3p1"


# Unknown::unknown(([], {}))


class Bseti(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "bseti"


# IOp::aes64im(['\n                                Rd_sd = _rvk_emu_aes64im(Rs1_sd);\n                            '],{})
class Aes64im(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "aes64im"


# Unknown::unknown(([], {}))


# IOp::aes64ks1i(['\n                                Rd_sd = _rvk_emu_aes64ks1i(Rs1_sd, imm);\n                            '],{'imm_type': 'int32_t', 'imm_code': ' imm = RNUM; '})
class Aes64ks1i(ImmOp_int32_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "aes64ks1i"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


class Bclri(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "bclri"


class Binvi(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "binvi"


# ROp::clz(['\n                            Rd = (mach_inst.rv_type == RV32)\n                                ? clz32(Rs1) : clz64(Rs1);\n                        '],{})
class Clz(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "clz"


# ROp::ctz(['\n                            Rd = (mach_inst.rv_type == RV32)\n                                ? ctz32(Rs1) : ctz64(Rs1);\n                        '],{})
class Ctz(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "ctz"


# ROp::cpop(['\n                            Rd = (mach_inst.rv_type == RV32)\n                                ? popCount(Rs1<31:0>) : popCount(Rs1);\n                        '],{})
class Cpop(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "cpop"


# ROp::sext_b(['\n                            Rd = sext_8(Rs1_ub);\n                        '],{})
class Sext_b(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sext_b"


# ROp::sext_h(['\n                            Rd = sext_16(Rs1_uh);\n                        '],{})
class Sext_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sext_h"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# IOp::addi(['\n                    Rd_sd = rvSext(Rs1_sd + imm);\n                '],{})
class Addi(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "addi"


# IOp::slti(['\n                    Rd = (rvSext(Rs1_sd) < imm) ? 1 : 0;\n                '],{})
class Slti(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "slti"


# IOp::sltiu(['\n                    Rd = (rvZext(Rs1) < imm) ? 1 : 0;\n                ', 'uint64_t'],{'imm_code': ' imm = rvZext(sext_12(IMM12)); '})
class Sltiu(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sltiu"


# IOp::xori(['\n                    Rd = rvSext(Rs1 ^ imm);\n                ', 'uint64_t'],{})
class Xori(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "xori"


class Srli(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "srli"


# IOp::unzip(['\n                            Rd_sw = _rvk_emu_unzip_32(Rs1_sw);\n                        '],{'imm_code': ' imm = SHAMT5; '})
class Unzip(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "unzip"


# Unknown::unknown(([], {}))


# IOp::orc_b(['\n                        uint64_t result = 0;\n                        result |= (Rs1<7:0> ? UINT64_C(0xff) : 0x0);\n                        result |= (Rs1<15:8> ? UINT64_C(0xff) : 0x0) << 8;\n                        result |= (Rs1<23:16> ? UINT64_C(0xff) : 0x0) << 16;\n                        result |= (Rs1<31:24> ? UINT64_C(0xff) : 0x0) << 24;\n                        result |= (Rs1<39:32> ? UINT64_C(0xff) : 0x0) << 32;\n                        result |= (Rs1<47:40> ? UINT64_C(0xff) : 0x0) << 40;\n                        result |= (Rs1<55:48> ? UINT64_C(0xff) : 0x0) << 48;\n                        result |= (Rs1<63:56> ? UINT64_C(0xff) : 0x0) << 56;\n                        Rd = rvSext(result);\n                    '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})
class Orc_b(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "orc_b"


class Srai(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "srai"


class Bexti(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "bexti"


class Rori(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "rori"


class Rev8(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "rev8"


# ROp::brev8((['\n                            if (mach_inst.rv_type == RV32) {\n                                Rd_sd = _rvk_emu_brev8_32(Rs1_sd);\n                            } else {\n                                Rd_sd = _rvk_emu_brev8_64(Rs1_sd);\n                            }\n                        '], {}))
class Brev8(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "brev8"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# Load::prefetch_i((['\n                                uint64_t temp = Mem_ub; temp = temp;\n                            '], {'offset_code': '\n                                offset = IMM7 << 5;\n                            ', 'mem_flags': ['PREFETCH'], 'inst_flags': 'IsInstPrefetch'}))
class Prefetch_i(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return (
            "prefetch_i "
            + str(self.offset)
            + "("
            + str(self.src_reg_idx(0))
            + ")"
        )


# Load::prefetch_r((['\n                                uint64_t temp = Mem_ub; temp = temp;\n                            '], {'offset_code': '\n                                offset = IMM7 << 5;\n                            ', 'mem_flags': ['PREFETCH'], 'inst_flags': 'IsDataPrefetch'}))
class Prefetch_r(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return (
            "prefetch_r "
            + str(self.offset)
            + "("
            + str(self.src_reg_idx(0))
            + ")"
        )


# Load::prefetch_w((['\n                                uint64_t temp = Mem_ub; temp = temp;\n                            '], {'offset_code': '\n                                offset = IMM7 << 5;\n                            ', 'mem_flags': ['PF_EXCLUSIVE'], 'inst_flags': 'IsDataPrefetch'}))
class Prefetch_w(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return (
            "prefetch_w "
            + str(self.offset)
            + "("
            + str(self.src_reg_idx(0))
            + ")"
        )


# IOp::ori_hint(['\n                            Rd = rvSext(Rs1 | imm);\n                        ', 'uint64_t'],{})
class Ori_hint(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "ori_hint"


# IOp::ori(['\n                        Rd = rvSext(Rs1 | imm);\n                    ', 'uint64_t'],{})
class Ori(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "ori"


# IOp::andi(['\n                    Rd = rvSext(Rs1 & imm);\n                ', 'uint64_t'],{})
class Andi(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "andi"


# Unknown::unknown(([], {}))


# UOp::auipc((['\n            Rd = rvSext(PC + (sext_20(imm) << 12));\n        '], {}))
class Auipc(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "auipc"


# IOp::addiw(['\n                        Rd_sw = (int32_t)(Rs1_sw + imm);\n                    ', 'int32_t'],{})
class Addiw(ImmOp_int32_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "addiw"


# IOp::slliw(['\n                            Rd_sd = Rs1_sw << imm;\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})
class Slliw(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "slliw"


# IOp::slli_uw(['\n                            Rd = ((uint64_t)(Rs1_uw)) << imm;\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})
class Slli_uw(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "slli_uw"


# IOp::clzw(['\n                                Rd = clz32(Rs1);\n                            '],{})
class Clzw(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "clzw"


# IOp::ctzw(['\n                                Rd = ctz32(Rs1);\n                            '],{})
class Ctzw(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "ctzw"


# IOp::cpopw(['\n                                Rd = popCount(Rs1<31:0>);\n                            '],{})
class Cpopw(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "cpopw"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# IOp::srliw(['\n                            Rd_sd = (int32_t)(Rs1_uw >> imm);\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})
class Srliw(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "srliw"


# IOp::sraiw(['\n                            Rd_sd = Rs1_sw >> imm;\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})
class Sraiw(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sraiw"


# IOp::roriw(['\n                            Rd = (int32_t) ((Rs1_uw >> imm)\n                                | (Rs1_uw << ((32 - imm) & (32 - 1))));\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})
class Roriw(ImmOp_uint64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "roriw"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# Store::sb(['\n                    Mem_ub = Rs2_ub;\n                '],{})
class Sb(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Store::sh(['\n                    Mem_uh = Rs2_uh;\n                '],{})
class Sh(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Store::sw(['\n                    Mem_uw = Rs2_uw;\n                '],{})
class Sw(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Store::sd(['\n                        Mem_ud = Rs2_ud;\n                    '],{})
class Sd(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# Store::fsh(['\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uh = unboxF16(boxF16(Fs2_bits));\n                '],{'inst_flags': 'FloatMemWriteOp'})
class Fsh(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Store::fsw(['\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uw = unboxF32(boxF32(Fs2_bits));\n                '],{'inst_flags': 'FloatMemWriteOp'})
class Fsw(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Store::fsd(['\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_ud = Fs2_bits;\n                '],{'inst_flags': 'FloatMemWriteOp'})
class Fsd(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# VseOp::vse8_v((['\n                            Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))


# VsSegOp::vsseg2e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg3e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg4e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg5e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg6e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg7e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg8e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# Unknown::unknown(([], {}))

# VsWholeOp::vs1r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})


# VsWholeOp::vs2r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})


# VsWholeOp::vs4r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})


# VsWholeOp::vs8r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})


# Unknown::unknown(([], {}))

# VsmOp::vsm_v((['\n                        Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                    '], {'inst_flags': 'SimdUnitStrideMaskStoreOp'}))


# Unknown::unknown(([], {}))

# VsIndexOp::vsuxei8_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# VsStrideOp::vsse8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg2e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg3e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg4e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg5e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg6e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg7e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg8e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# Unknown::unknown(([], {}))

# VsIndexOp::vsoxei8_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# Unknown::unknown(([], {}))

# VseOp::vse16_v((['\n                            Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))


# VsSegOp::vsseg2e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg3e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg4e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg5e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg6e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg7e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg8e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VsIndexOp::vsuxei16_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# VsStrideOp::vsse16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg2e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg3e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg4e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg5e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg6e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg7e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg8e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# Unknown::unknown(([], {}))

# VsIndexOp::vsoxei16_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# Unknown::unknown(([], {}))

# VseOp::vse32_v((['\n                            Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))


# VsSegOp::vsseg2e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg3e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg4e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg5e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg6e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg7e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg8e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VsIndexOp::vsuxei32_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# VsStrideOp::vsse32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg2e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg3e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg4e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg5e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg6e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg7e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg8e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# Unknown::unknown(([], {}))

# VsIndexOp::vsoxei32_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# Unknown::unknown(([], {}))

# VseOp::vse64_v((['\n                            Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))


# VsSegOp::vsseg2e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg3e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg4e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg5e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg6e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg7e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg8e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VsIndexOp::vsuxei64_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# VsStrideOp::vsse64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg2e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg3e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg4e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg5e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg6e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg7e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg8e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# Unknown::unknown(([], {}))

# VsIndexOp::vsoxei64_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# LoadReserved::lr_w((['\n                    Rd_sd = Mem_sw;\n                '], {'mem_flags': ['LLSC', 'ARCH_BITS & XlateFlags::LR']}))


# CPP: class Lr_w : public LoadReserved
# CPP:     {
# CPP: public:
# CPP:         // Constructor
# CPP:         Lr_w(ExtMachInst mach_inst)
# CPP: protected:
# CPP:         class Lr_wMicro
# CPP:     }
# CPP: class Lr_w::Lr_wMicro : public LoadReservedMicro
# CPP:     {
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP: public:
# CPP:         // Constructor
# CPP:         Lr_wMicro(ExtMachInst mach_inst, Lr_w *_p)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault initiateAcc(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault completeAcc(PacketPtr, ExecContext *,
# CPP:                           trace::InstRecord *) const override
# CPP:     }
# StoreCond::sc_w((['\n                    Mem_uw = Rs2_uw;\n                ', '\n                    Rd = rvSext(result);\n                '], {'inst_flags': 'IsStoreConditional', 'mem_flags': 'LLSC'}))


# CPP: class Sc_w : public StoreCond
# CPP:     {
# CPP: public:
# CPP:         // Constructor
# CPP:         Sc_w(ExtMachInst mach_inst)
# CPP: protected:
# CPP:         class Sc_wMicro
# CPP:     }
# CPP: class Sc_w::Sc_wMicro : public StoreCondMicro
# CPP:     {
# CPP: private:
# reg_idx arrays: 2 src, 1 dest
# CPP: public:
# CPP:         // Constructor
# CPP:         Sc_wMicro(ExtMachInst mach_inst, Sc_w *_p)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault initiateAcc(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault completeAcc(PacketPtr, ExecContext *,
# CPP:                           trace::InstRecord *) const override
# CPP:     }
# AtomicMemOp::amoadd_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_int32_t *amo_op =\n                          new AtomicGenericOp_int32_t(Rs2_sw,\n                                  [](int32_t* b, int32_t a){\n                                      int32_t mem_data = letoh(*b);\n                                      int32_t new_data = mem_data + a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amoadd_w(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amoadd_wRMW:
    pass


# AtomicMemOp::amoswap_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){ *b = a; });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amoswap_w(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amoswap_wRMW:
    pass


# AtomicMemOp::amoxor_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){\n                                      uint32_t mem_data = letoh(*b);\n                                      uint32_t new_data = mem_data ^ a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amoxor_w(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amoxor_wRMW:
    pass


# AtomicMemOp::amoor_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){\n                                      uint32_t mem_data = letoh(*b);\n                                      uint32_t new_data = mem_data | a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amoor_w(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amoor_wRMW:
    pass


# AtomicMemOp::amoand_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){\n                                      uint32_t mem_data = letoh(*b);\n                                      uint32_t new_data = mem_data & a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amoand_w(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amoand_wRMW:
    pass


# AtomicMemOp::amomin_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_int32_t *amo_op =\n                      new AtomicGenericOp_int32_t(Rs2_sw,\n                        [](int32_t* b, int32_t a){\n                            int32_t mem_data = letoh(*b);\n                            int32_t new_data = (a < mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amomin_w(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amomin_wRMW:
    pass


# AtomicMemOp::amomax_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_int32_t *amo_op =\n                      new AtomicGenericOp_int32_t(Rs2_sw,\n                        [](int32_t* b, int32_t a){\n                            int32_t mem_data = letoh(*b);\n                            int32_t new_data = (a > mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amomax_w(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amomax_wRMW:
    pass


# AtomicMemOp::amominu_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                      new AtomicGenericOp_uint32_t(Rs2_uw,\n                        [](uint32_t* b, uint32_t a){\n                            uint32_t mem_data = letoh(*b);\n                            uint32_t new_data = (a < mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amominu_w(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amominu_wRMW:
    pass


# AtomicMemOp::amomaxu_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                      new AtomicGenericOp_uint32_t(Rs2_uw,\n                        [](uint32_t* b, uint32_t a){\n                            uint32_t mem_data = letoh(*b);\n                            uint32_t new_data = (a > mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amomaxu_w(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amomaxu_wRMW:
    pass


# Unknown::unknown(([], {}))

# LoadReserved::lr_d((['\n                        Rd_sd = Mem_sd;\n                    '], {'mem_flags': ['LLSC', 'ARCH_BITS & XlateFlags::LR']}))


# CPP: class Lr_d : public LoadReserved
# CPP:     {
# CPP: public:
# CPP:         // Constructor
# CPP:         Lr_d(ExtMachInst mach_inst)
# CPP: protected:
# CPP:         class Lr_dMicro
# CPP:     }
# CPP: class Lr_d::Lr_dMicro : public LoadReservedMicro
# CPP:     {
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP: public:
# CPP:         // Constructor
# CPP:         Lr_dMicro(ExtMachInst mach_inst, Lr_d *_p)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault initiateAcc(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault completeAcc(PacketPtr, ExecContext *,
# CPP:                           trace::InstRecord *) const override
# CPP:     }
# StoreCond::sc_d((['\n                        Mem = Rs2;\n                    ', '\n                        Rd = result;\n                    '], {'mem_flags': 'LLSC', 'inst_flags': 'IsStoreConditional'}))


# CPP: class Sc_d : public StoreCond
# CPP:     {
# CPP: public:
# CPP:         // Constructor
# CPP:         Sc_d(ExtMachInst mach_inst)
# CPP: protected:
# CPP:         class Sc_dMicro
# CPP:     }
# CPP: class Sc_d::Sc_dMicro : public StoreCondMicro
# CPP:     {
# CPP: private:
# reg_idx arrays: 2 src, 1 dest
# CPP: public:
# CPP:         // Constructor
# CPP:         Sc_dMicro(ExtMachInst mach_inst, Sc_d *_p)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault initiateAcc(ExecContext *, trace::InstRecord *) const override
# CPP:         Fault completeAcc(PacketPtr, ExecContext *,
# CPP:                           trace::InstRecord *) const override
# CPP:     }
# AtomicMemOp::amoadd_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_int64_t *amo_op =\n                              new AtomicGenericOp_int64_t(Rs2_sd,\n                                      [](int64_t* b, int64_t a){\n                                          int64_t mem_data = letoh(*b);\n                                          int64_t new_data = mem_data + a;\n                                          *b = htole(new_data);\n                                      });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amoadd_d(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amoadd_dRMW:
    pass


# AtomicMemOp::amoswap_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                      [](uint64_t* b, uint64_t a){ *b = a; });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amoswap_d(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amoswap_dRMW:
    pass


# AtomicMemOp::amoxor_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                     [](uint64_t* b, uint64_t a){\n                                         uint64_t mem_data = letoh(*b);\n                                         uint64_t new_data = mem_data ^ a;\n                                         *b = htole(new_data);\n                                     });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amoxor_d(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amoxor_dRMW:
    pass


# AtomicMemOp::amoor_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                     [](uint64_t* b, uint64_t a){\n                                         uint64_t mem_data = letoh(*b);\n                                         uint64_t new_data = mem_data | a;\n                                         *b = htole(new_data);\n                                     });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amoor_d(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amoor_dRMW:
    pass


# AtomicMemOp::amoand_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                     [](uint64_t* b, uint64_t a){\n                                         uint64_t mem_data = letoh(*b);\n                                         uint64_t new_data = mem_data & a;\n                                         *b = htole(new_data);\n                                     });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amoand_d(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amoand_dRMW:
    pass


# AtomicMemOp::amomin_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_int64_t *amo_op =\n                          new AtomicGenericOp_int64_t(Rs2_sd,\n                            [](int64_t* b, int64_t a){\n                                int64_t mem_data = letoh(*b);\n                                int64_t new_data = (a < mem_data) ?\n                                                    a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amomin_d(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amomin_dRMW:
    pass


# AtomicMemOp::amomax_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_int64_t *amo_op =\n                          new AtomicGenericOp_int64_t(Rs2_sd,\n                            [](int64_t* b, int64_t a){\n                                int64_t mem_data = letoh(*b);\n                                int64_t new_data = (a > mem_data) ?\n                                                    a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amomax_d(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amomax_dRMW:
    pass


# AtomicMemOp::amominu_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                          new AtomicGenericOp_uint64_t(Rs2_ud,\n                            [](uint64_t* b, uint64_t a){\n                                uint64_t mem_data = letoh(*b);\n                                uint64_t new_data = (a < mem_data) ?\n                                                     a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amominu_d(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amominu_dRMW:
    pass


# AtomicMemOp::amomaxu_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                          new AtomicGenericOp_uint64_t(Rs2_ud,\n                            [](uint64_t* b, uint64_t a){\n                                uint64_t mem_data = letoh(*b);\n                                uint64_t new_data = (a > mem_data) ?\n                                                     a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
class Amomaxu_d(AtomicMemOp):
    def __init__(self, mach_inst):
        pass


class Amomaxu_dRMW:
    pass


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# ROp::add(['\n                            Rd = rvSext(Rs1_sd + Rs2_sd);\n                        '],{})
class Add(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "add"


# ROp::sub(['\n                            Rd = rvSext(Rs1_sd - Rs2_sd);\n                        '],{})
class Sub(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sub"


# Unknown::unknown(([], {}))


# ROp::mul(['\n                            Rd = rvSext(Rs1_sd * Rs2_sd);\n                        ', 'IntMultOp'],{})
class Mul(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "mul"


# Unknown::unknown(([], {}))


# ROp::sha512sum0r(['\n                                Rd_sw = _rvk_emu_sha512sum0r(Rs1_sw, Rs2_sw);\n                            '],{})
class Sha512sum0r(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sha512sum0r"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# ROp::sha512sum1r(['\n                                Rd_sw = _rvk_emu_sha512sum1r(Rs1_sw, Rs2_sw);\n                            '],{})
class Sha512sum1r(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sha512sum1r"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# ROp::sha512sig0l(['\n                                Rd_sw = _rvk_emu_sha512sig0l(Rs1_sw, Rs2_sw);\n                            '],{})
class Sha512sig0l(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sha512sig0l"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# ROp::sha512sig1l(['\n                                Rd_sw = _rvk_emu_sha512sig1l(Rs1_sw, Rs2_sw);\n                            '],{})
class Sha512sig1l(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sha512sig1l"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# ROp::sha512sig0h(['\n                                Rd_sw = _rvk_emu_sha512sig0h(Rs1_sw, Rs2_sw);\n                            '],{})
class Sha512sig0h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sha512sig0h"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# ROp::sha512sig1h(['\n                                Rd_sw = _rvk_emu_sha512sig1h(Rs1_sw, Rs2_sw);\n                            '],{})
class Sha512sig1h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sha512sig1h"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# BSOp::aes32esi((['\n                            Rd_sw = _rvk_emu_aes32esi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))
class Aes32esi(BSOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "aes32esi"


# Unknown::unknown(([], {}))


# BSOp::aes32esmi((['\n                            Rd_sw = _rvk_emu_aes32esmi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))
class Aes32esmi(BSOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "aes32esmi"


# Unknown::unknown(([], {}))


# BSOp::aes32dsi((['\n                            Rd_sw = _rvk_emu_aes32dsi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))
class Aes32dsi(BSOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "aes32dsi"


# Unknown::unknown(([], {}))


# BSOp::aes32dsmi((['\n                            Rd_sw = _rvk_emu_aes32dsmi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))
class Aes32dsmi(BSOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "aes32dsmi"


# Unknown::unknown(([], {}))


# BSOp::sm4ed((['\n                        Rd_sw = _rvk_emu_sm4ed(Rs1_sw, Rs2_sw, bs);\n                    '], {}))
class Sm4ed(BSOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sm4ed"


# ROp::aes64es(['\n                                Rd_sd = _rvk_emu_aes64es(Rs1_sd, Rs2_sd);\n                            '],{})
class Aes64es(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "aes64es"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# BSOp::sm4ks((['\n                        Rd_sw = _rvk_emu_sm4ks(Rs1_sw, Rs2_sw, bs);\n                    '], {}))
class Sm4ks(BSOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sm4ks"


# ROp::aes64esm(['\n                                Rd_sd = _rvk_emu_aes64esm(Rs1_sd, Rs2_sd);\n                            '],{})
class Aes64esm(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "aes64esm"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# ROp::aes64ds(['\n                                Rd_sd = _rvk_emu_aes64ds(Rs1_sd, Rs2_sd);\n                            '],{})
class Aes64ds(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "aes64ds"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# ROp::aes64dsm(['\n                                Rd_sd = _rvk_emu_aes64dsm(Rs1_sd, Rs2_sd);\n                            '],{})
class Aes64dsm(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "aes64dsm"


# Unknown::unknown(([], {}))


# ROp::aes64ks2(['\n                                Rd_sd = _rvk_emu_aes64ks2(Rs1_sd, Rs2_sd);\n                            '],{})
class Aes64ks2(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "aes64ks2"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# ROp::sll(['\n                        Rd = rvSext(Rs1 << rvSelect(Rs2<4:0>, Rs2<5:0>));\n                    '],{})
class Sll(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sll"


# ROp::mulh(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = mulh_int32_t(Rs1_sd, Rs2_sd);\n                        } else {\n                            Rd_sd = mulh_int64_t(Rs1_sd, Rs2_sd);\n                        }\n                    ', 'IntMultOp'],{})
class Mulh(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "mulh"


# ROp::clmul(['\n                        uint64_t result = 0;\n                        for (int i = 0; i < rvSelect(32, 64); i++) {\n                            if ((Rs2 >> i) & 1) {\n                                result ^= Rs1 << i;\n                            }\n                        }\n                        Rd = rvSext(result);\n                    '],{})
class Clmul(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "clmul"


# ROp::bset(['\n                        Rs2 &= rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 | (UINT64_C(1) << Rs2));\n                    '],{})
class Bset(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "bset"


# ROp::bclr(['\n                        Rs2 &= rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 & (~(UINT64_C(1) << Rs2)));\n                    '],{})
class Bclr(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "bclr"


# ROp::rol(['\n                        uint64_t xlen = rvSelect(32, 64);\n                        int shamt = Rs2 & (xlen - 1);\n                        Rd = rvSext((Rs1 << shamt)\n                            | (rvZext(Rs1) >> ((xlen - shamt) & (xlen - 1))));\n                    '],{})
class Rol(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "rol"


# ROp::binv(['\n                        Rs2 &= rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 ^ (UINT64_C(1) << Rs2));\n                    '],{})
class Binv(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "binv"


# Unknown::unknown(([], {}))


# ROp::slt(['\n                        Rd = (rvSext(Rs1_sd) < rvSext(Rs2_sd)) ? 1 : 0;\n                    '],{})
class Slt(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "slt"


# ROp::mulhsu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = mulhsu_int32_t(Rs1_sd, Rs2);\n                        } else {\n                            Rd_sd = mulhsu_int64_t(Rs1_sd, Rs2);\n                        }\n                    ', 'IntMultOp'],{})
class Mulhsu(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "mulhsu"


# ROp::clmulr(['\n                        uint64_t result = 0;\n                        uint64_t xlen = rvSelect(32, 64);\n                        uint64_t zextRs1 = rvZext(Rs1);\n                        for (int i = 0; i < xlen; i++) {\n                            if ((Rs2 >> i) & 1) {\n                                result ^= zextRs1 >> (xlen-i-1);\n                            }\n                        }\n                        Rd = rvSext(result);\n                    '],{})
class Clmulr(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "clmulr"


# ROp::sh1add(['\n                        Rd = rvSext((Rs1 << 1) + Rs2);\n                    '],{})
class Sh1add(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sh1add"


# ROp::xperm4(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = _rvk_emu_xperm4_32(Rs1_sd, Rs2_sd);\n                        } else {\n                            Rd_sd = _rvk_emu_xperm4_64(Rs1_sd, Rs2_sd);\n                        }\n                    '],{})
class Xperm4(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "xperm4"


# Unknown::unknown(([], {}))


# ROp::sltu(['\n                        Rd = (rvZext(Rs1) < rvZext(Rs2)) ? 1 : 0;\n                    '],{})
class Sltu(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sltu"


# ROp::mulhu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd = (int32_t)mulhu_uint32_t(Rs1, Rs2);\n                        } else {\n                            Rd = mulhu_uint64_t(Rs1, Rs2);\n                        }\n                    ', 'IntMultOp'],{})
class Mulhu(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "mulhu"


# ROp::clmulh(['\n                        uint64_t result = 0;\n                        uint64_t xlen = rvSelect(32, 64);\n                        uint64_t zextRs1 = rvZext(Rs1);\n                        for (int i = 1; i < xlen; i++) {\n                            if ((Rs2 >> i) & 1) {\n                                result ^= zextRs1 >> (xlen-i);\n                            }\n                        }\n                        // The MSB can never be 1, no need to sign extend.\n                        Rd = result;\n                    '],{})
class Clmulh(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "clmulh"


# Unknown::unknown(([], {}))


# ROp::xor(['\n                        Rd = rvSext(Rs1 ^ Rs2);\n                    '],{})
class Xor(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "xor"


# ROp::div(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = div_int32_t(Rs1, Rs2);\n                        } else {\n                            Rd_sd = div_int64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})
class Div(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "div"


# ROp::pack(['\n                        int xlen = rvSelect(32, 64);\n                        Rd = rvSext(\n                            (bits(Rs2, xlen/2-1, 0) << (xlen / 2)) | \\\n                            bits(Rs1, xlen/2-1, 0)\n                        );\n                    '],{})
class Pack(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "pack"


# ROp::min(['\n                        Rd_sd = std::min(rvSext(Rs1_sd), rvSext(Rs2_sd));\n                    '],{})
class Min(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "min"


# ROp::sh2add(['\n                        Rd = rvSext((Rs1 << 2) + Rs2);\n                    '],{})
class Sh2add(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sh2add"


# ROp::xperm8(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = _rvk_emu_xperm8_32(Rs1_sd, Rs2_sd);\n                        } else {\n                            Rd_sd = _rvk_emu_xperm8_64(Rs1_sd, Rs2_sd);\n                        }\n                    '],{})
class Xperm8(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "xperm8"


# ROp::xnor(['\n                        Rd = rvSext(~(Rs1 ^ Rs2));\n                    '],{})
class Xnor(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "xnor"


# Unknown::unknown(([], {}))


# ROp::srl(['\n                        Rd = rvSext(rvZext(Rs1) >>\n                                    rvSelect(Rs2<4:0>, Rs2<5:0>));\n                    '],{})
class Srl(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "srl"


# ROp::divu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd = (int32_t)divu_uint32_t(Rs1, Rs2);\n                        } else {\n                            Rd = divu_uint64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})
class Divu(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "divu"


# ROp::czero_eqz(['\n                        Rd = rvSext(Rs2) == 0 ? 0 : rvSext(Rs1);\n                    '],{})
class Czero_eqz(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "czero_eqz"


# ROp::sra(['\n                        Rd = rvSext(Rs1_sd) >> rvSelect(Rs2<4:0>, Rs2<5:0>);\n                    '],{})
class Sra(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sra"


# ROp::minu(['\n                        Rd = rvSext(std::min(rvZext(Rs1), rvZext(Rs2)));\n                    '],{})
class Minu(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "minu"


# ROp::bext(["\n                        Rs2 &= (rvSelect(32, 64) - 1);\n                        // It doesn't need to sign ext because MSB is always 0\n                        Rd = (Rs1 >> Rs2) & 0x1;\n                    "],{})
class Bext(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "bext"


# ROp::ror(['\n                        uint64_t xlen = rvSelect(32, 64);\n                        int shamt = Rs2 & (xlen - 1);\n                        Rd = rvSext((rvZext(Rs1) >> shamt)\n                            | (Rs1 << ((xlen - shamt) & (xlen - 1))));\n                    '],{})
class Ror(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "ror"


# Unknown::unknown(([], {}))


# ROp::or(['\n                        Rd = rvSext(Rs1 | Rs2);\n                    '],{})
class Or(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "or"


# ROp::rem(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = rem_int32_t(Rs1, Rs2);\n                        } else {\n                            Rd_sd = rem_int64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})
class Rem(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "rem"


# ROp::max(['\n                        Rd_sd = std::max(rvSext(Rs1_sd), rvSext(Rs2_sd));\n                    '],{})
class Max(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "max"


# ROp::sh3add(['\n                        Rd = rvSext((Rs1 << 3) + Rs2);\n                    '],{})
class Sh3add(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sh3add"


# ROp::orn(['\n                        Rd = rvSext(Rs1 | (~Rs2));\n                    '],{})
class Orn(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "orn"


# Unknown::unknown(([], {}))


# ROp::and(['\n                        Rd = rvSext(Rs1 & Rs2);\n                    '],{})
class And(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "and"


# ROp::remu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd = (int32_t)remu_uint32_t(Rs1, Rs2);\n                        } else {\n                            Rd = remu_uint64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})
class Remu(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "remu"


# ROp::packh(["\n                        // It doesn't need to sign ext as MSB is always 0\n                        Rd = (Rs2_ub << 8) | Rs1_ub;\n                    "],{})
class Packh(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "packh"


# ROp::maxu(['\n                        Rd = rvSext(std::max(rvZext(Rs1), rvZext(Rs2)));\n                    '],{})
class Maxu(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "maxu"


# ROp::czero_nez(['\n                        Rd = rvSext(Rs2) != 0 ? 0 : rvSext(Rs1);\n                    '],{})
class Czero_nez(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "czero_nez"


# ROp::andn(['\n                        Rd = rvSext(Rs1 & (~Rs2));\n                    '],{})
class Andn(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "andn"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# UOp::lui((['\n            Rd = (sext_20(imm) << 12);\n        '], {}))
class Lui(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "lui"


# ROp::addw(['\n                            Rd_sd = Rs1_sw + Rs2_sw;\n                        '],{})
class Addw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "addw"


# ROp::mulw(['\n                            Rd_sd = (int32_t)(Rs1_sw*Rs2_sw);\n                        ', 'IntMultOp'],{})
class Mulw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "mulw"


# ROp::add_uw(['\n                            Rd = Rs1_uw + Rs2;\n                        '],{})
class Add_uw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "add_uw"


# ROp::subw(['\n                            Rd_sd = Rs1_sw - Rs2_sw;\n                        '],{})
class Subw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "subw"


# Unknown::unknown(([], {}))


# ROp::sllw(['\n                            Rd_sd = Rs1_sw << Rs2<4:0>;\n                        '],{})
class Sllw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sllw"


# ROp::rolw(['\n                            int shamt = Rs2 & (32 - 1);\n                            Rd = (int32_t) ((Rs1_uw << shamt)\n                                | (Rs1_uw >> ((32 - shamt) & (32 - 1))));\n                        '],{})
class Rolw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "rolw"


# Unknown::unknown(([], {}))


# ROp::sh1add_uw(['\n                            Rd = (((uint64_t)Rs1_uw) << 1) + Rs2;\n                        '],{})
class Sh1add_uw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sh1add_uw"


# Unknown::unknown(([], {}))


# ROp::divw(['\n                            Rd_sd = div_int32_t(Rs1, Rs2);\n                        ', 'IntDivOp'],{})
class Divw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "divw"


# ROp::packw(['\n                            Rd_sd = sext_32((Rs2_uh << 16) | Rs1_uh);\n                        '],{})
class Packw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "packw"


# ROp::sh2add_uw(['\n                            Rd = (((uint64_t)Rs1_uw) << 2) + Rs2;\n                        '],{})
class Sh2add_uw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sh2add_uw"


# Unknown::unknown(([], {}))


# ROp::srlw(['\n                            Rd_sd = (int32_t)(Rs1_uw >> Rs2<4:0>);\n                        '],{})
class Srlw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "srlw"


# ROp::divuw(['\n                            Rd = sext_32(divu_uint32_t(Rs1, Rs2));\n                        ', 'IntDivOp'],{})
class Divuw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "divuw"


# ROp::sraw(['\n                            Rd_sd = Rs1_sw >> Rs2<4:0>;\n                        '],{})
class Sraw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sraw"


# ROp::rorw(['\n                            int shamt = Rs2 & (32 - 1);\n                            Rd = (int32_t) ((Rs1_uw >> shamt)\n                                | (Rs1_uw << ((32 - shamt) & (32 - 1))));\n                        '],{})
class Rorw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "rorw"


# Unknown::unknown(([], {}))


# ROp::remw(['\n                            Rd_sd = rem_int32_t(Rs1, Rs2);\n                        ', 'IntDivOp'],{})
class Remw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "remw"


# ROp::sh3add_uw(['\n                            Rd = (((uint64_t)Rs1_uw) << 3) + Rs2;\n                        '],{})
class Sh3add_uw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sh3add_uw"


# Unknown::unknown(([], {}))


# ROp::remuw(['\n                        Rd = sext_32(remu_uint32_t(Rs1, Rs2));\n                    ', 'IntDivOp'],{})
class Remuw(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "remuw"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# FPROp::fmadd_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(freg(Fs1_bits)),\n                                         f32(freg(Fs2_bits)),\n                                         f32(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
class Fmadd_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmadd_s"


# FPROp::fmadd_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(freg(Fs1_bits)),\n                                         f64(freg(Fs2_bits)),\n                                         f64(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
class Fmadd_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmadd_d"


# FPROp::fmadd_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(freg(Fs1_bits)),\n                                         f16(freg(Fs2_bits)),\n                                         f16(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
class Fmadd_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmadd_h"


# Unknown::unknown(([], {}))


# FPROp::fmsub_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(freg(Fs1_bits)),\n                                    f32(freg(Fs2_bits)),\n                                    f32(f32(freg(Fs3_bits)).v ^\n                                        mask(31, 31))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
class Fmsub_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmsub_s"


# FPROp::fmsub_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(freg(Fs1_bits)),\n                                    f64(freg(Fs2_bits)),\n                                    f64(f64(freg(Fs3_bits)).v ^\n                                        mask(63, 63))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
class Fmsub_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmsub_d"


# FPROp::fmsub_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(freg(Fs1_bits)),\n                                    f16(freg(Fs2_bits)),\n                                    f16(f16(freg(Fs3_bits)).v ^\n                                        mask(15, 15))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
class Fmsub_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmsub_h"


# Unknown::unknown(([], {}))


# FPROp::fnmsub_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(f32(freg(Fs1_bits)).v ^\n                                             mask(31, 31)),\n                                         f32(freg(Fs2_bits)),\n                                         f32(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
class Fnmsub_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fnmsub_s"


# FPROp::fnmsub_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(f64(freg(Fs1_bits)).v ^\n                                             mask(63, 63)),\n                                         f64(freg(Fs2_bits)),\n                                         f64(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
class Fnmsub_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fnmsub_d"


# FPROp::fnmsub_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(f16(freg(Fs1_bits)).v ^\n                                             mask(15, 15)),\n                                         f16(freg(Fs2_bits)),\n                                         f16(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
class Fnmsub_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fnmsub_h"


# Unknown::unknown(([], {}))


# FPROp::fnmadd_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(f32(freg(Fs1_bits)).v ^\n                                             mask(31, 31)),\n                                    f32(freg(Fs2_bits)),\n                                    f32(f32(freg(Fs3_bits)).v ^\n                                        mask(31, 31))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
class Fnmadd_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fnmadd_s"


# FPROp::fnmadd_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(f64(freg(Fs1_bits)).v ^\n                                             mask(63, 63)),\n                                    f64(freg(Fs2_bits)),\n                                    f64(f64(freg(Fs3_bits)).v ^\n                                        mask(63, 63))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
class Fnmadd_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fnmadd_d"


# FPROp::fnmadd_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(f16(freg(Fs1_bits)).v ^\n                                             mask(15, 15)),\n                                    f16(freg(Fs2_bits)),\n                                    f16(f16(freg(Fs3_bits)).v ^\n                                        mask(15, 15))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
class Fnmadd_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fnmadd_h"


# Unknown::unknown(([], {}))


# FPROp::fadd_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_add(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
class Fadd_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fadd_s"


# FPROp::fadd_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_add(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
class Fadd_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fadd_d"


# FPROp::fadd_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_add(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
class Fadd_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fadd_h"


# FPROp::fsub_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_sub(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
class Fsub_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsub_s"


# FPROp::fsub_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_sub(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
class Fsub_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsub_d"


# FPROp::fsub_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_sub(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
class Fsub_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsub_h"


# FPROp::fmul_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mul(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultOp'],{})
class Fmul_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmul_s"


# FPROp::fmul_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mul(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultOp'],{})
class Fmul_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmul_d"


# FPROp::fmul_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mul(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultOp'],{})
class Fmul_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmul_h"


# FPROp::fdiv_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_div(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatDivOp'],{})
class Fdiv_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fdiv_s"


# FPROp::fdiv_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_div(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatDivOp'],{})
class Fdiv_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fdiv_d"


# FPROp::fdiv_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_div(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatDivOp'],{})
class Fdiv_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fdiv_h"


# FPROp::fsgnj_s(['\n                        auto sign = bits(unboxF32(Fs2_bits), 31);\n                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
class Fsgnj_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsgnj_s"


# FPROp::fsgnjn_s(['\n                        auto sign = ~bits(unboxF32(Fs2_bits), 31);\n                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
class Fsgnjn_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsgnjn_s"


# FPROp::fsgnjx_s(['\n                        auto sign = bits(\n                            unboxF32(Fs1_bits) ^ unboxF32(Fs2_bits), 31);\n                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
class Fsgnjx_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsgnjx_s"


# Unknown::unknown(([], {}))


# FPROp::fsgnj_d(['\n                        Fd_bits = insertBits(Fs2_bits, 62, 0, Fs1_bits);\n                    ', 'FloatMiscOp'],{})
class Fsgnj_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsgnj_d"


# FPROp::fsgnjn_d(['\n                        Fd_bits = insertBits(~Fs2_bits, 62, 0, Fs1_bits);\n                    ', 'FloatMiscOp'],{})
class Fsgnjn_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsgnjn_d"


# FPROp::fsgnjx_d(['\n                        Fd_bits = insertBits(\n                                Fs1_bits ^ Fs2_bits, 62, 0, Fs1_bits);\n                    ', 'FloatMiscOp'],{})
class Fsgnjx_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsgnjx_d"


# Unknown::unknown(([], {}))


# FPROp::fsgnj_h(['\n                        auto sign = bits(unboxF16(Fs2_bits), 15);\n                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
class Fsgnj_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsgnj_h"


# FPROp::fsgnjn_h(['\n                        auto sign = ~bits(unboxF16(Fs2_bits), 15);\n                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
class Fsgnjn_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsgnjn_h"


# FPROp::fsgnjx_h(['\n                        auto sign = bits(\n                            unboxF16(Fs1_bits) ^ unboxF16(Fs2_bits), 15);\n                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
class Fsgnjx_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsgnjx_h"


# Unknown::unknown(([], {}))


# FPROp::fmin_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        float32_t fd;\n                        bool less = f32_lt_quiet(fs1, fs2) ||\n                            (f32_eq(fs1, fs2) && bits(fs1.v, 31));\n\n                        fd = less || isNaNF32UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF32UI(fs1.v) && isNaNF32UI(fs2.v))\n                            fd = f32(defaultNaNF32UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})
class Fmin_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmin_s"


# FPROp::fmax_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        float32_t fd;\n                        bool greater = f32_lt_quiet(fs2, fs1) ||\n                            (f32_eq(fs2, fs1) && bits(fs2.v, 31));\n\n                        fd = greater || isNaNF32UI(fs2.v) ? fs1: fs2;\n                        if (isNaNF32UI(fs1.v) && isNaNF32UI(fs2.v))\n                            fd = f32(defaultNaNF32UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})
class Fmax_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmax_s"


# FPROp::fminm_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        bool less = f32_lt_quiet(fs1, fs2) ||\n                                    (f32_eq(fs2, fs1) && (fs1.v & F32_SIGN));\n                        if (isNaNF32UI(fs1.v) || isNaNF32UI(fs2.v)) {\n                            Fd_bits = freg(f32(defaultNaNF32UI)).v;\n                        }\n                        else {\n                            Fd_bits = less ? fs1.v : fs2.v;\n                        }\n                        ', 'FloatCmpOp'],{})
class Fminm_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fminm_s"


# FPROp::fmaxm_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        bool greater = f32_lt_quiet(fs2, fs1) ||\n                                    (f32_eq(fs2, fs1) && (fs2.v & F32_SIGN));\n                        if (isNaNF32UI(fs1.v) || isNaNF32UI(fs2.v)) {\n                            Fd_bits = freg(f32(defaultNaNF32UI)).v;\n                        }\n                        else {\n                            Fd_bits = greater ? fs1.v : fs2.v;\n                        }\n                        ', 'FloatCmpOp'],{})
class Fmaxm_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmaxm_s"


# Unknown::unknown(([], {}))


# FPROp::fmin_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        float64_t fd;\n                        bool less = f64_lt_quiet(fs1, fs2) ||\n                            (f64_eq(fs1, fs2) && bits(fs1.v, 63));\n\n                        fd = less || isNaNF64UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF64UI(fs1.v) && isNaNF64UI(fs2.v))\n                            fd = f64(defaultNaNF64UI);\n                        Fd_bits = freg(fd).v;\n                    ', 'FloatCmpOp'],{})
class Fmin_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmin_d"


# FPROp::fmax_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        float64_t fd;\n                        bool greater = f64_lt_quiet(fs2, fs1) ||\n                            (f64_eq(fs2, fs1) && bits(fs2.v, 63));\n\n                        fd = greater || isNaNF64UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF64UI(fs1.v) && isNaNF64UI(fs2.v))\n                            fd = f64(defaultNaNF64UI);\n                        Fd_bits = freg(fd).v;\n                    ', 'FloatCmpOp'],{})
class Fmax_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmax_d"


# FPROp::fminm_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        bool less = f64_lt_quiet(fs1, fs2) ||\n                                    (f64_eq(fs2, fs1) && (fs1.v & F64_SIGN));\n                        if (isNaNF64UI(fs1.v) || isNaNF64UI(fs2.v)) {\n                            Fd_bits = freg(f64(defaultNaNF64UI)).v;\n                        }\n                        else {\n                            Fd_bits = less ? fs1.v : fs2.v;\n                        }\n                    ', 'FloatCmpOp'],{})
class Fminm_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fminm_d"


# FPROp::fmaxm_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        bool greater = f64_lt_quiet(fs2, fs1) ||\n                                    (f64_eq(fs2, fs1) && (fs2.v & F64_SIGN));\n                        if (isNaNF64UI(fs1.v) || isNaNF64UI(fs2.v)) {\n                            Fd_bits = freg(f64(defaultNaNF64UI)).v;\n                        }\n                        else {\n                            Fd_bits = greater ? fs1.v : fs2.v;\n                        }\n                    ', 'FloatCmpOp'],{})
class Fmaxm_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmaxm_d"


# Unknown::unknown(([], {}))


# FPROp::fmin_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        float16_t fd;\n                        bool less = f16_lt_quiet(fs1, fs2) ||\n                            (f16_eq(fs1, fs2) && bits(fs1.v, 15));\n\n                        fd = less || isNaNF16UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF16UI(fs1.v) && isNaNF16UI(fs2.v))\n                            fd = f16(defaultNaNF16UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})
class Fmin_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmin_h"


# FPROp::fmax_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        float16_t fd;\n                        bool greater = f16_lt_quiet(fs2, fs1) ||\n                            (f16_eq(fs2, fs1) && bits(fs2.v, 15));\n\n                        fd = greater || isNaNF16UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF16UI(fs1.v) && isNaNF16UI(fs2.v))\n                            fd = f16(defaultNaNF16UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})
class Fmax_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmax_h"


# FPROp::fminm_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        bool less = f16_lt_quiet(fs1, fs2) ||\n                                    (f16_eq(fs2, fs1) && (fs1.v & F16_SIGN));\n                        if (isNaNF16UI(fs1.v) || isNaNF16UI(fs2.v)) {\n                            Fd_bits = freg(f16(defaultNaNF16UI)).v;\n                        }\n                        else {\n                            Fd_bits = less ? fs1.v : fs2.v;\n                        }\n                        ', 'FloatCmpOp'],{})
class Fminm_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fminm_h"


# FPROp::fmaxm_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        bool greater = f16_lt_quiet(fs2, fs1) ||\n                                    (f16_eq(fs2, fs1) && (fs2.v & F16_SIGN));\n                        if (isNaNF16UI(fs1.v) || isNaNF16UI(fs2.v))\n                            Fd_bits = freg(f16(defaultNaNF16UI)).v;\n                        else\n                            Fd_bits = greater ? fs1.v : fs2.v;\n                        ', 'FloatCmpOp'],{})
class Fmaxm_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmaxm_h"


# Unknown::unknown(([], {}))


# FPROp::fcvt_s_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_to_f32(f64(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Fcvt_s_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_s_d"


# FPROp::fcvt_s_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_to_f32(f16(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Fcvt_s_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_s_h"


# FPROp::fround_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_roundToInt(\n                            f32(freg(Fs1_bits)), rm, false));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Fround_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fround_s"


# FPROp::froundnx_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_roundToInt(\n                            f32(freg(Fs1_bits)), rm, true));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Froundnx_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "froundnx_s"


# Unknown::unknown(([], {}))


# FPROp::fcvt_d_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_to_f64(f32(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Fcvt_d_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_d_s"


# FPROp::fcvt_d_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_to_f64(f16(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Fcvt_d_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_d_h"


# FPROp::fround_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_roundToInt(\n                            f64(freg(Fs1_bits)), rm, false));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Fround_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fround_d"


# FPROp::froundnx_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_roundToInt(\n                            f64(freg(Fs1_bits)), rm, true));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Froundnx_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "froundnx_d"


# Unknown::unknown(([], {}))


# FPROp::fcvt_h_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_to_f16(f32(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Fcvt_h_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_h_s"


# FPROp::fcvt_h_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_to_f16(f64(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Fcvt_h_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_h_d"


# FPROp::fround_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_roundToInt(\n                            f16(freg(Fs1_bits)), rm, false));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Fround_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fround_h"


# FPROp::froundnx_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_roundToInt(\n                            f16(freg(Fs1_bits)), rm, true));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Froundnx_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "froundnx_h"


# Unknown::unknown(([], {}))


class Fsqrt_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsqrt_s"


class Fsqrt_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsqrt_d"


class Fsqrt_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fsqrt_h"


# FPROp::fle_s(['\n                        Rd = f32_le(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Fle_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fle_s"


# FPROp::flt_s(['\n                        Rd = f32_lt(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Flt_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "flt_s"


# FPROp::feq_s(['\n                        Rd = f32_eq(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Feq_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "feq_s"


# FPROp::fleq_s(['\n                        Rd = f32_le_quiet(f32(freg(Fs1_bits)),\n                            f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Fleq_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fleq_s"


# FPROp::fltq_s(['\n                        Rd = f32_lt_quiet(f32(freg(Fs1_bits)),\n                            f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Fltq_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fltq_s"


# Unknown::unknown(([], {}))


# FPROp::fle_d(['\n                        Rd = f64_le(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Fle_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fle_d"


# FPROp::flt_d(['\n                        Rd = f64_lt(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Flt_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "flt_d"


# FPROp::feq_d(['\n                        Rd = f64_eq(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Feq_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "feq_d"


# FPROp::fleq_d(['\n                        Rd = f64_le_quiet(f64(freg(Fs1_bits)),\n                            f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Fleq_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fleq_d"


# FPROp::fltq_d(['\n                        Rd = f64_lt_quiet(f64(freg(Fs1_bits)),\n                            f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Fltq_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fltq_d"


# Unknown::unknown(([], {}))


# FPROp::fle_h(['\n                        Rd = f16_le(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Fle_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fle_h"


# FPROp::flt_h(['\n                        Rd = f16_lt(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Flt_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "flt_h"


# FPROp::feq_h(['\n                        Rd = f16_eq(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Feq_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "feq_h"


# FPROp::fleq_h(['\n                        Rd = f16_le_quiet(f16(freg(Fs1_bits)),\n                            f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Fleq_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fleq_h"


# FPROp::fltq_h(['\n                        Rd = f16_lt_quiet(f16(freg(Fs1_bits)),\n                            f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
class Fltq_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fltq_h"


# Unknown::unknown(([], {}))


# FPROp::fmvp_d_x(['\n                            ui64_f64 ui;\n                            ui.ui = ((uint64_t)Rs2) << 32;\n                            ui.ui |= (uint32_t)Rs1;\n                            Fd_bits = freg(f64(ui.ui)).v;\n                        ', 'FloatCvtOp'],{})
class Fmvp_d_x(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmvp_d_x"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# FPROp::fcvt_w_s(['\n                        RM_REQUIRED;\n                        Rd_sd = sext_32(f32_to_i32(f32(freg(Fs1_bits)), rm,\n                                                    true));\n                    ', 'FloatCvtOp'],{})
class Fcvt_w_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_w_s"


# FPROp::fcvt_wu_s(['\n                        RM_REQUIRED;\n                        Rd = sext_32(f32_to_ui32(f32(freg(Fs1_bits)), rm,\n                                                  true));\n                    ', 'FloatCvtOp'],{})
class Fcvt_wu_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_wu_s"


# FPROp::fcvt_l_s(['\n                            RM_REQUIRED;\n                            Rd_sd = f32_to_i64(f32(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
class Fcvt_l_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_l_s"


# Unknown::unknown(([], {}))


# FPROp::fcvt_lu_s(['\n                            RM_REQUIRED;\n                            Rd = f32_to_ui64(f32(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
class Fcvt_lu_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_lu_s"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# FPROp::fcvt_w_d(['\n                        RM_REQUIRED;\n                        Rd_sd = sext_32(f64_to_i32(f64(freg(Fs1_bits)), rm,\n                                                    true));\n                    ', 'FloatCvtOp'],{})
class Fcvt_w_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_w_d"


# FPROp::fcvt_wu_d(['\n                        RM_REQUIRED;\n                        Rd = sext_32(f64_to_ui32(f64(freg(Fs1_bits)), rm,\n                                                  true));\n                    ', 'FloatCvtOp'],{})
class Fcvt_wu_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_wu_d"


# FPROp::fcvt_l_d(['\n                            RM_REQUIRED;\n                            Rd_sd = f64_to_i64(f64(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
class Fcvt_l_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_l_d"


# Unknown::unknown(([], {}))


# FPROp::fcvt_lu_d(['\n                            RM_REQUIRED;\n                            Rd = f64_to_ui64(f64(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
class Fcvt_lu_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_lu_d"


# Unknown::unknown(([], {}))


# FPROp::fcvtmod_w_d(['\n                        RM_REQUIRED;\n\n                        uint64_t a = f64(freg(Fs1_bits)).v;\n\n                        uint32_t sign = signF64UI(a);\n                        uint32_t exp  = expF64UI(a);\n                        uint64_t frac = fracF64UI(a);\n\n                        bool inexact = false;\n                        bool invalid = false;\n\n                        if (exp == 0) {\n                            inexact = (frac != 0);\n                            frac = 0;\n                        } else if (exp == 0x7ff) {\n                            \n                            invalid = true;\n                            frac = 0;\n                        } else {\n                            int true_exp = exp - 1023;\n                            int shift = true_exp - 52;\n\n                            \n                            frac |= 1ull << 52;\n\n                            \n                            if (shift >= 64) {\n                                \n                                frac = 0;\n                            } else  if ((shift >= 0) && (shift < 64)) {\n                                \n                                frac <<= shift;\n                            } else if ((shift > -64) && (shift < 0)) {\n                                \n                                inexact = (frac << (64 + shift)) != 0;\n                                frac >>= -shift;\n                            } else {\n                                \n                                frac = 0;\n                                inexact = true;\n                            }\n\n                            \n                            if (true_exp > 31 || frac\n                                > (sign ? 0x80000000ull : 0x7fffffff)) {\n                                \n                                invalid = true;\n                                inexact = false;  \n                            }\n\n                            \n                            if (sign) {\n                                frac = -frac;\n                            }\n                        }\n\n                        Rd = sext_32(frac);\n                        softfloat_exceptionFlags =\n                            (inexact ? softfloat_flag_inexact : 0) |\n                            (invalid ? softfloat_flag_invalid : 0);\n                    ', 'FloatCvtOp'],{})
class Fcvtmod_w_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvtmod_w_d"


# Unknown::unknown(([], {}))


# FPROp::fcvt_w_h(['\n                        RM_REQUIRED;\n                        Rd_sd = sext_32(f16_to_i32(f16(freg(Fs1_bits)), rm,\n                                                    true));\n                    ', 'FloatCvtOp'],{})
class Fcvt_w_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_w_h"


# FPROp::fcvt_wu_h(['\n                        RM_REQUIRED;\n                        Rd = sext_32(f16_to_ui32(f16(freg(Fs1_bits)), rm,\n                                                  true));\n                    ', 'FloatCvtOp'],{})
class Fcvt_wu_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_wu_h"


# FPROp::fcvt_l_h(['\n                            RM_REQUIRED;\n                            Rd_sd = f16_to_i64(f16(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
class Fcvt_l_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_l_h"


# Unknown::unknown(([], {}))


# FPROp::fcvt_lu_h(['\n                            RM_REQUIRED;\n                            Rd = f16_to_ui64(f16(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
class Fcvt_lu_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_lu_h"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# FPROp::fcvt_s_w(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(i32_to_f32(Rs1_sw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
class Fcvt_s_w(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_s_w"


# FPROp::fcvt_s_wu(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(ui32_to_f32(Rs1_uw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
class Fcvt_s_wu(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_s_wu"


# FPROp::fcvt_s_l(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(i64_to_f32(Rs1_ud));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
class Fcvt_s_l(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_s_l"


# Unknown::unknown(([], {}))


# FPROp::fcvt_s_lu(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(ui64_to_f32(Rs1));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
class Fcvt_s_lu(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_s_lu"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# FPROp::fcvt_d_w(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(i32_to_f64(Rs1_sw));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Fcvt_d_w(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_d_w"


# FPROp::fcvt_d_wu(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(ui32_to_f64(Rs1_uw));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Fcvt_d_wu(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_d_wu"


# FPROp::fcvt_d_l(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(i64_to_f64(Rs1_sd));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
class Fcvt_d_l(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_d_l"


# Unknown::unknown(([], {}))


# FPROp::fcvt_d_lu(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(ui64_to_f64(Rs1));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
class Fcvt_d_lu(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_d_lu"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# FPROp::fcvt_h_w(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(i32_to_f16((int32_t)Rs1_sw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
class Fcvt_h_w(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_h_w"


# FPROp::fcvt_h_wu(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(ui32_to_f16((uint32_t)Rs1_uw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
class Fcvt_h_wu(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_h_wu"


# FPROp::fcvt_h_l(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(i64_to_f16(Rs1_ud));\n                            Fd_bits = fd.v;\n                            ', 'FloatCvtOp'],{})
class Fcvt_h_l(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_h_l"


# Unknown::unknown(([], {}))


# FPROp::fcvt_h_lu(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(ui64_to_f16(Rs1));\n                            Fd_bits = fd.v;\n                            ', 'FloatCvtOp'],{})
class Fcvt_h_lu(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fcvt_h_lu"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# FPROp::fmv_x_w(['\n                        uint64_t result = (uint32_t)Fs1_bits;\n                        if ((result&0x80000000) != 0) {\n                            result |= (0xFFFFFFFFULL << 32);\n                        }\n                        Rd = result;\n                    ', 'FloatCvtOp'],{})
class Fmv_x_w(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmv_x_w"


# FPROp::fclass_s(['\n                        Rd = rvSext(f32_classify(f32(freg(Fs1_bits))));\n                    ', 'FloatMiscOp'],{})
class Fclass_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fclass_s"


# Unknown::unknown(([], {}))


# FPROp::fmv_x_d(['\n                                Rd = freg(Fs1_bits).v;\n                            ', 'FloatCvtOp'],{})
class Fmv_x_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmv_x_d"


# Unknown::unknown(([], {}))


# FPROp::fmvh_x_d(['\n                                ui64_f64 ui;\n                                ui.f = f64(freg(Fs1_bits));\n                                Rd = sext_32(ui.ui >> 32);\n                            ', 'FloatCvtOp'],{})
class Fmvh_x_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmvh_x_d"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# FPROp::fclass_d(['\n                        Rd = f64_classify(f64(freg(Fs1_bits)));\n                    ', 'FloatMiscOp'],{})
class Fclass_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fclass_d"


# Unknown::unknown(([], {}))


# FPROp::fmv_x_h(['\n                        uint64_t result = (uint16_t)Fs1_bits;\n                        if ((result&0x8000) != 0) {\n                            result |= (0xFFFFFFFFFFFFULL << 16);\n                        }\n                        Rd = result;\n                    ', 'FloatCvtOp'],{})
class Fmv_x_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmv_x_h"


# FPROp::fclass_h(['\n                        Rd = f16_classify(f16(freg(Fs1_bits)));\n                    ', 'FloatMiscOp'],{})
class Fclass_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fclass_h"


# Unknown::unknown(([], {}))


# FPROp::fmv_w_x(['\n                            freg_t fd;\n                            fd = freg(f32(Rs1_uw));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
class Fmv_w_x(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmv_w_x"


# FPROp::fli_s(['\n                            static const uint32_t imm[32] = {\n                                [0b00000] = 0xbf800000,  \n                                [0b00001] = 0x00800000,  \n                                [0b00010] = 0x37800000,  \n                                [0b00011] = 0x38000000,  \n                                [0b00100] = 0x3b800000,  \n                                [0b00101] = 0x3c000000,  \n                                [0b00110] = 0x3d800000,  \n                                [0b00111] = 0x3e000000,  \n                                [0b01000] = 0x3e800000,  \n                                [0b01001] = 0x3ea00000,  \n                                [0b01010] = 0x3ec00000,  \n                                [0b01011] = 0x3ee00000,  \n                                [0b01100] = 0x3f000000,  \n                                [0b01101] = 0x3f200000,  \n                                [0b01110] = 0x3f400000,  \n                                [0b01111] = 0x3f600000,  \n                                [0b10000] = 0x3f800000,  \n                                [0b10001] = 0x3fa00000,  \n                                [0b10010] = 0x3fc00000,  \n                                [0b10011] = 0x3fe00000,  \n                                [0b10100] = 0x40000000,  \n                                [0b10101] = 0x40200000,  \n                                [0b10110] = 0x40400000,  \n                                [0b10111] = 0x40800000,  \n                                [0b11000] = 0x41000000,  \n                                [0b11001] = 0x41800000,  \n                                [0b11010] = 0x43000000,  \n                                [0b11011] = 0x43800000,  \n                                [0b11100] = 0x47000000,  \n                                [0b11101] = 0x47800000,  \n                                [0b11110] = 0x7f800000,  \n                                [0b11111] = defaultNaNF32UI\n                            };\n                            freg_t fd;\n                            fd = freg(f32(imm[RS1]));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
class Fli_s(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fli_s"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# FPROp::fmv_d_x(['\n                            freg_t fd;\n                            fd = freg(f64(Rs1));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
class Fmv_d_x(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmv_d_x"


# Unknown::unknown(([], {}))


# FPROp::fli_d(['\n                        static const uint64_t imm[32] = {\n                            [0b00000] = 0xbff0000000000000ull,  \n                            [0b00001] = 0x0010000000000000ull,  \n                            [0b00010] = 0x3ef0000000000000ull,  \n                            [0b00011] = 0x3f00000000000000ull,  \n                            [0b00100] = 0x3f70000000000000ull,  \n                            [0b00101] = 0x3f80000000000000ull,  \n                            [0b00110] = 0x3fb0000000000000ull,  \n                            [0b00111] = 0x3fc0000000000000ull,  \n                            [0b01000] = 0x3fd0000000000000ull,  \n                            [0b01001] = 0x3fd4000000000000ull,  \n                            [0b01010] = 0x3fd8000000000000ull,  \n                            [0b01011] = 0x3fdc000000000000ull,  \n                            [0b01100] = 0x3fe0000000000000ull,  \n                            [0b01101] = 0x3fe4000000000000ull,  \n                            [0b01110] = 0x3fe8000000000000ull,  \n                            [0b01111] = 0x3fec000000000000ull,  \n                            [0b10000] = 0x3ff0000000000000ull,  \n                            [0b10001] = 0x3ff4000000000000ull,  \n                            [0b10010] = 0x3ff8000000000000ull,  \n                            [0b10011] = 0x3ffc000000000000ull,  \n                            [0b10100] = 0x4000000000000000ull,  \n                            [0b10101] = 0x4004000000000000ull,  \n                            [0b10110] = 0x4008000000000000ull,  \n                            [0b10111] = 0x4010000000000000ull,  \n                            [0b11000] = 0x4020000000000000ull,  \n                            [0b11001] = 0x4030000000000000ull,  \n                            [0b11010] = 0x4060000000000000ull,  \n                            [0b11011] = 0x4070000000000000ull,  \n                            [0b11100] = 0x40e0000000000000ull,  \n                            [0b11101] = 0x40f0000000000000ull,  \n                            [0b11110] = 0x7ff0000000000000ull,  \n                            [0b11111] = defaultNaNF64UI\n                        };\n                        freg_t fd;\n                        fd = freg(f64(imm[RS1]));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Fli_d(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fli_d"


# Unknown::unknown(([], {}))


# FPROp::fmv_h_x(['\n                        freg_t fd;\n                        fd = freg(f16(Rs1_uh));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Fmv_h_x(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fmv_h_x"


# FPROp::fli_h(['\n                        static const uint16_t imm[32] = {\n                            [0b00000] = 0xbc00,  \n                            [0b00001] = 0x0400,  \n                            [0b00010] = 0x0100,  \n                            [0b00011] = 0x0200,  \n                            [0b00100] = 0x1c00,  \n                            [0b00101] = 0x2000,  \n                            [0b00110] = 0x2c00,  \n                            [0b00111] = 0x3000,  \n                            [0b01000] = 0x3400,  \n                            [0b01001] = 0x3500,  \n                            [0b01010] = 0x3600,  \n                            [0b01011] = 0x3700,  \n                            [0b01100] = 0x3800,  \n                            [0b01101] = 0x3900,  \n                            [0b01110] = 0x3a00,  \n                            [0b01111] = 0x3b00,  \n                            [0b10000] = 0x3c00,  \n                            [0b10001] = 0x3d00,  \n                            [0b10010] = 0x3e00,  \n                            [0b10011] = 0x3f00,  \n                            [0b10100] = 0x4000,  \n                            [0b10101] = 0x4100,  \n                            [0b10110] = 0x4200,  \n                            [0b10111] = 0x4400,  \n                            [0b11000] = 0x4800,  \n                            [0b11001] = 0x4c00,  \n                            [0b11010] = 0x5800,  \n                            [0b11011] = 0x5c00,  \n                            [0b11100] = 0x7800,  \n                            [0b11101] = 0x7c00,  \n                            [0b11110] = 0x7c00,  \n                            [0b11111] = defaultNaNF16UI\n                        };\n                        freg_t fd;\n                        fd = freg(f16(imm[RS1]));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
class Fli_h(RegOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "fli_h"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntFormat::vadd_vv(['\n                        Vd_vu[i] = Vs2_vu[i] + Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntFormat::vandn_vv(['\n                        Vd_vu[i] = Vs2_vu[i] & (~Vs1_vu[i]);\n                    ', 'OPIVV', 'SimdAluOp'],{})


# VectorIntFormat::vsub_vv(['\n                        Vd_vu[i] = Vs2_vu[i] - Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntFormat::vminu_vv(['\n                        Vd_vu[i] = Vs2_vu[i] < Vs1_vu[i] ?\n                                Vs2_vu[i] : Vs1_vu[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntFormat::vmin_vv(['\n                        Vd_vi[i] = Vs2_vi[i] < Vs1_vi[i] ?\n                                Vs2_vi[i] : Vs1_vi[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntFormat::vmaxu_vv(['\n                        Vd_vu[i] = Vs2_vu[i] > Vs1_vu[i] ?\n                                Vs2_vu[i] : Vs1_vu[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntFormat::vmax_vv(['\n                        Vd_vi[i] = Vs2_vi[i] > Vs1_vi[i] ?\n                                Vs2_vi[i] : Vs1_vi[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntFormat::vand_vv(['\n                        Vd_vu[i] = Vs2_vu[i] & Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAluOp'],{})


# VectorIntFormat::vor_vv(['\n                        Vd_vu[i] = Vs2_vu[i] | Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAluOp'],{})


# VectorIntFormat::vxor_vv(['\n                        Vd_vu[i] = Vs2_vu[i] ^ Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAluOp'],{})


# VectorGatherFormat::vrgather_vv((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint64_t idx = Vs1_vu[i]\n                                - vs2_elems * vs2_idx;\n                            if (Vs1_vu[i] >= vlmax)\n                                Vd_vu[i] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVV', 'SimdMiscOp'], {}))


# VectorGatherFormat::vrgatherei16_vv((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint32_t idx = Vs1_uh[i + vs1_bias]\n                                - vs2_elems * vs2_idx;\n                            if (Vs1_uh[i + vs1_bias] >= vlmax)\n                                Vd_vu[i + vd_bias] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i + vd_bias] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVV', 'SimdMiscOp'], {}))


# VectorIntFormat::vadc_vvm(['\n                            Vd_vi[i] = Vs2_vi[i] + Vs1_vi[i]\n                                    + elem_mask(v0, ei);\n                        ', 'OPIVV', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vsbc_vvm(['\n                            Vd_vi[i] = Vs2_vi[i] - Vs1_vi[i]\n                                    - elem_mask(v0, ei);\n                        ', 'OPIVV', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vror_vv(['\n                        Vd_vu[i] =   (Vs2_vu[i] >> (Vs1_vu[i] & (sew - 1)))\n                                   | (Vs2_vu[i] <<\n                                        ((sew - Vs1_vu[i]) & (sew - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vrol_vv(['\n                        Vd_vu[i] =   (Vs2_vu[i] << (Vs1_vu[i] & (sew - 1)))\n                                   | (Vs2_vu[i] >>\n                                        ((sew - Vs1_vu[i]) & (sew - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vmerge_vvm(['\n                            Vd_vu[i] = elem_mask(v0, ei)\n                                    ? Vs1_vu[i]\n                                    : Vs2_vu[i];\n                        ', 'OPIVV', 'SimdMiscOp'],{})


# VectorIntFormat::vmv_v_v(['\n                                Vd_vu[i] = Vs1_vu[i];\n                            ', 'OPIVV', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntVxsatFormat::vsaddu_vv(['\n                        Vd_vu[i] = sat_addu_vu(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsadd_vv(['\n                        Vd_vu[i] = sat_add_vi(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vssubu_vv(['\n                        Vd_vu[i] = sat_subu_vu(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vssub_vv(['\n                        Vd_vu[i] = sat_sub_vi(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsmul_vv(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        bool overflow = Vs1_vi[i] == Vs2_vi[i] &&\n                                        Vs1_vi[i] == min;\n                        __int128_t result = (__int128_t)Vs1_vi[i] *\n                                            (__int128_t)Vs2_vi[i];\n                        result = int_rounding___int128_t(\n                            result, 0 , sew - 1);\n                        result = result >> (sew - 1);\n                        if (overflow) {\n                            result = max;\n                            *vxsatptr = true;\n                        }\n\n                        Vd_vi[i] = (vi)result;\n                    ', 'OPIVV', 'SimdMultOp'],{})


# VectorIntFormat::vsll_vv(['\n                        Vd_vu[i] = Vs2_vu[i] << (Vs1_vu[i] & (sew - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vsrl_vv(['\n                        Vd_vu[i] = Vs2_vu[i] >> (Vs1_vu[i] & (sew - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vsra_vv(['\n                        Vd_vi[i] = Vs2_vi[i] >> (Vs1_vu[i] & (sew - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vssrl_vv(['\n                        int sh = Vs1_vu[i] & (sew - 1);\n                        __uint128_t val = Vs2_vu[i];\n\n                        val = int_rounding___uint128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vu[i] = val >> sh;\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vssra_vv(['\n                        int sh = Vs1_vi[i] & (sew - 1);\n                        __int128_t val = Vs2_vi[i];\n\n                        val = int_rounding___int128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vi[i] = val >> sh;\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorReduceIntWideningFormat::vwredsumu_vs(['\n                        Vd_vwu[0] = reduce_loop(std::plus_vwu(),\n                            Vs1_vwu, Vs2_vu);\n                    ', 'OPIVV', 'SimdReduceAddOp'],{})


# VectorReduceIntWideningFormat::vwredsum_vs(['\n                        Vd_vwu[0] = reduce_loop(std::plus_vwi(),\n                            Vs1_vwi, Vs2_vi);\n                    ', 'OPIVV', 'SimdReduceAddOp'],{})


# VectorIntMaskFormat::vmadc_vvm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vu[i], Vs1_vu[i],\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmadc_vv(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vu[i], Vs1_vu[i]));\n                        ', 'OPIVV', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmsbc_vvm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Vs1_vi[i],\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmsbc_vv(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Vs1_vi[i]));\n                        ', 'OPIVV', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmseq_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] == Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsne_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] != Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsltu_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] < Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmslt_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] < Vs1_vi[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsleu_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] <= Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsle_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] <= Vs1_vi[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntNarrowingFormat::vnsrl_wv(['\n                        Vd_vu[i + offset] = (vu)(Vs2_vwu[i] >>\n                            ((vwu)Vs1_vu[i + offset] & (sew * 2 - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnsra_wv(['\n                        Vd_vi[i + offset] = (vi)(Vs2_vwi[i] >>\n                            ((vwu)Vs1_vu[i + offset] & (sew * 2 - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnclipu_wv(['\n                        vu max = std::numeric_limits_vu::max();\n                        uint64_t sign_mask =\n                            std::numeric_limits_uint64_t::max() << sew;\n                        __uint128_t res = Vs2_vwu[i];\n                        unsigned shift = Vs1_vu[i + offset] & ((sew * 2) - 1);\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res & sign_mask) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vu[i + offset] = (vu)res;\n                    ', 'OPIVV', 'SimdCvtOp'],{})


# VectorIntNarrowingFormat::vnclip_wv(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        __int128_t res = Vs2_vwi[i];\n                        unsigned shift = Vs1_vi[i + offset] & ((sew * 2) - 1);\n\n                        res = int_rounding___int128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res < min) {\n                            res = min;\n                            // TODO: vxsat\n                        } else if (res > max) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vi[i + offset] = (vi)res;\n                    ', 'OPIVV', 'SimdCvtOp'],{})


# VectorIntWideningFormat::vwsll_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) <<\n                            (vwu(Vs1_vu[i + offset]) & ((vwu(sew) << 1) - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatFormat::vfadd_vv((['\n                    auto fd = fadd_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatAddOp'], {}))


# VectorReduceFloatFormat::vfredusum_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fadd_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceAddOp'], {}))


# VectorFloatFormat::vfsub_vv((['\n                    auto fd = fsub_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatAddOp'], {}))


# VectorReduceFloatFormat::vfredosum_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fadd_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceAddOp', 'IsSerializeAfter'], {}))


# VectorFloatFormat::vfmin_vv((['\n                    auto fd = fmin_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatCmpOp'], {}))


# VectorReduceFloatFormat::vfredmin_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fmin_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceCmpOp'], {}))


# VectorFloatFormat::vfmax_vv((['\n                    auto fd = fmax_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatCmpOp'], {}))


# VectorReduceFloatFormat::vfredmax_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fmax_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceCmpOp'], {}))


# VectorFloatFormat::vfsgnj_vv((['\n                    Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                         ftype_et(Vs1_vu[i]),\n                                         false, false).v;\n                ', 'OPFVV', 'SimdFloatCvtOp'], {}))


# VectorFloatFormat::vfsgnjn_vv((['\n                    Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                         ftype_et(Vs1_vu[i]),\n                                         true, false).v;\n                ', 'OPFVV', 'SimdFloatCvtOp'], {}))


# VectorFloatFormat::vfsgnjx_vv((['\n                    Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                         ftype_et(Vs1_vu[i]),\n                                         false, true).v;\n                ', 'OPFVV', 'SimdFloatCvtOp'], {}))


# VectorNonSplitFormat::vfmv_f_s((['\n                            freg_t fd = freg(ftype_et(Vs2_vu[0]));\n                            Fd_bits = fd.v;\n                        ', 'OPFVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# VectorFloatCvtFormat::vfcvt_f_xu_v(['\n                            auto fd = ui_to_f_et(Vs2_vu[i]);\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatCvtFormat::vfcvt_f_x_v(['\n                            auto fd = i_to_f_et(Vs2_vu[i]);\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatCvtFormat::vfcvt_rtz_xu_f_v(['\n                            Vd_vu[i] = f_to_ui_et(ftype_et(Vs2_vu[i]),\n                                                   softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatCvtFormat::vfcvt_rtz_x_f_v(['\n                            Vd_vu[i] = f_to_i_et(ftype_et(Vs2_vu[i]),\n                                                  softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatWideningCvtFormat::vfwcvt_f_xu_v(['\n                            auto fd = ui_to_wf_vu(Vs2_vu[i + offset]);\n                            Vd_vwu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatWideningCvtFormat::vfwcvt_f_x_v(['\n                            auto fd = i_to_wf_vu(Vs2_vu[i + offset]);\n                            Vd_vwu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatWideningCvtFormat::vfwcvt_f_f_v(['\n                            auto fd = f_to_wf_et(\n                                ftype_et(Vs2_vu[i + offset]));\n                            Vd_vwu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatWideningCvtFormat::vfwcvt_rtz_xu_f_v(['\n                            Vd_vwu[i] = f_to_wui_et(\n                                ftype_et(Vs2_vu[i + offset]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatWideningCvtFormat::vfwcvt_rtz_x_f_v(['\n                            Vd_vwu[i] = f_to_wi_et(\n                                ftype_et(Vs2_vu[i + offset]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatNarrowingCvtFormat::vfncvt_f_xu_w(['\n                            auto fd = ui_to_nf_et(Vs2_vwu[i]);\n                            Vd_vu[i + offset] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatNarrowingCvtFormat::vfncvt_f_x_w(['\n                            auto fd = i_to_nf_et(Vs2_vwu[i]);\n                            Vd_vu[i + offset] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatNarrowingCvtFormat::vfncvt_f_f_w(['\n                            auto fd = f_to_nf_et(ftype_ewt(Vs2_vwu[i]));\n                            Vd_vu[i + offset] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatNarrowingCvtFormat::vfncvt_rtz_xu_f_w(['\n                            Vd_vu[i + offset] = f_to_nui_vu(\n                                ftype_ewt(Vs2_vwu[i]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatNarrowingCvtFormat::vfncvt_rtz_x_f_w(['\n                            Vd_vu[i + offset] = f_to_ni_vu(\n                                ftype_ewt(Vs2_vwu[i]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatCvtFormat::vfsqrt_v(['\n                            auto fd = fsqrt_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatSqrtOp'],{})


# VectorFloatCvtFormat::vfrsqrt7_v(['\n                            auto fd = frsqrte7_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatSqrtOp'],{})


# VectorFloatCvtFormat::vfrec7_v(['\n                            auto fd = frecip7_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatDivOp'],{})


# VectorFloatCvtFormat::vfclass_v(['\n                            auto fd = fclassify_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatMaskFormat::vmfeq_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            feq_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfle_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            fle_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmflt_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            flt_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfne_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            !feq_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


# VectorFloatFormat::vfdiv_vv(['\n                        auto fd = fdiv_et(ftype_et(Vs2_vu[i]),\n                                           ftype_et(Vs1_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatDivOp'],{})


# VectorFloatFormat::vfmul_vv(['\n                        auto fd = fmul_et(ftype_et(Vs2_vu[i]),\n                                           ftype_et(Vs1_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultOp'],{})


# VectorFloatFormat::vfmadd_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmadd_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_et(Vs1_vu[i]),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmsub_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_et(Vs1_vu[i]),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmsub_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmacc_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]),\n                                            ftype_et(Vs3_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmacc_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs1_vu[i])),\n                                            ftype_et(Vs2_vu[i]),\n                                            fneg(ftype_et(Vs3_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmsac_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]),\n                                            fneg(ftype_et(Vs3_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmsac_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs1_vu[i])),\n                                            ftype_et(Vs2_vu[i]),\n                                            ftype_et(Vs3_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorReduceFloatWideningFormat::vfwredusum_vs((['\n                        Vd_vwu[0] = reduce_loop(\n                            [](const vwu& src1, const vu& src2) {\n                                return fadd_ewt(\n                                    ftype_ewt(src1),\n                                    f_to_wf_et(ftype_et(src2))\n                                );\n                            }, Vs1_vwu, Vs2_vu);\n                    ', 'OPFVV', 'SimdFloatReduceAddOp'], {}))


# VectorReduceFloatWideningFormat::vfwredosum_vs((['\n                        Vd_vwu[0] = reduce_loop(\n                            [](const vwu& src1, const vu& src2) {\n                                return fadd_ewt(\n                                    ftype_ewt(src1),\n                                    f_to_wf_et(ftype_et(src2))\n                                );\n                            }, Vs1_vwu, Vs2_vu);\n                    ', 'OPFVV', 'SimdFloatReduceAddOp', 'IsSerializeAfter'], {}))


# VectorFloatWideningFormat::vfwadd_vv(['\n                        auto fd = fadd_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwsub_vv(['\n                        auto fd = fsub_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwadd_wv(['\n                        auto fd = fadd_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwsub_wv(['\n                        auto fd = fsub_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwmul_vv(['\n                        auto fd = fmul_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultOp'],{})


# VectorFloatWideningFormat::vfwmacc_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_et(Vs1_vu[i + offset])),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwnmacc_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_et(Vs1_vu[i + offset]))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwmsac_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_et(Vs1_vu[i + offset])),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwnmsac_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_et(Vs1_vu[i + offset]))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# Unknown::unknown(([], {}))

# VectorReduceIntFormat::vredsum_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::plus_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAddOp'],{})


# VectorReduceIntFormat::vredand_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::bit_and_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAluOp'],{})


# VectorReduceIntFormat::vredor_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::bit_or_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAluOp'],{})


# VectorReduceIntFormat::vredxor_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::bit_xor_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAluOp'],{})


# VectorReduceIntFormat::vredminu_vs(['\n                        Vd_vu[0] =\n                            reduce_loop([](const vu& src1, const vu& src2) {\n                                return std::min_vu(src1, src2);\n                            }, Vs1_vu, Vs2_vu);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


# VectorReduceIntFormat::vredmin_vs(['\n                        Vd_vi[0] =\n                            reduce_loop([](const vi& src1, const vi& src2) {\n                                return std::min_vi(src1, src2);\n                            }, Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


# VectorReduceIntFormat::vredmaxu_vs(['\n                        Vd_vu[0] =\n                            reduce_loop([](const vu& src1, const vu& src2) {\n                                return std::max_vu(src1, src2);\n                            }, Vs1_vu, Vs2_vu);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


# VectorReduceIntFormat::vredmax_vs(['\n                        Vd_vi[0] =\n                            reduce_loop([](const vi& src1, const vi& src2) {\n                                return std::max_vi(src1, src2);\n                            }, Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


# VectorIntFormat::vaaddu_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] + Vs1_vu[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntFormat::vaadd_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] + Vs1_vi[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntFormat::vasubu_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] - Vs1_vu[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntFormat::vasub_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] - Vs1_vi[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntFormat::vclmul_vv(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Vs1_vu[i];\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 0; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 << j;\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vclmulh_vv(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Vs1_vu[i];\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 1; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 >> (64-j);\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorNonSplitFormat::vmv_x_s((['\n                            Rd_ud = Vs2_vi[0];\n                        ', 'OPMVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# Vector1Vs1RdMaskFormat::vcpop_m((['\n                        uint64_t popcount = 0;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if(this->vm){\n                                popcount += vs2_lsb;\n                            }else{\n                                bool do_mask = elem_mask(v0, i);\n                                popcount += (vs2_lsb && do_mask);\n                            }\n                        }\n                        Rd_vu = popcount;\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# Vector1Vs1RdMaskFormat::vfirst_m((['\n                        int64_t pos = -1;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            if(this->vm == 0){\n                                if(elem_mask(v0, i)==0){\n                                    continue;\n                                }\n                            }\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (vs2_lsb) {\n                                pos = i;\n                                break;\n                            }\n                        }\n                        Rd_vu = pos;\n                    ', 'OPMVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# VectorIntExtFormat::vzext_vf8(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vu[i] = Vs2_vextu[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


# VectorIntExtFormat::vsext_vf8(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vi[i] = Vs2_vext[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


# VectorIntExtFormat::vzext_vf4(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vu[i] = Vs2_vextu[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


# VectorIntExtFormat::vsext_vf4(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vi[i] = Vs2_vext[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


# VectorIntExtFormat::vzext_vf2(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vu[i] = Vs2_vextu[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


# VectorIntExtFormat::vsext_vf2(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vi[i] = Vs2_vext[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


# Unknown::unknown(([], {}))

# Vector1Vs1VdMaskFormat::vmsbf_m((['\n                        bool has_one = false;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (this->vm || elem_mask(v0, i)){\n                                uint64_t res = 0;\n                                if (!has_one && !vs2_lsb) {\n                                    res = 1;\n                                } else if (!has_one && vs2_lsb) {\n                                    has_one = true;\n                                }\n                                Vd_ub[i/8] = ASSIGN_VD_BIT(i, res);\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# Vector1Vs1VdMaskFormat::vmsof_m((['\n                        bool has_one = false;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (this->vm || elem_mask(v0, i)){\n                                uint64_t res = 0;\n                                if (!has_one && vs2_lsb) {\n                                    has_one = true;\n                                    res = 1;\n                                }\n                                Vd_ub[i/8] = ASSIGN_VD_BIT(i, res);\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# Vector1Vs1VdMaskFormat::vmsif_m((['\n                        bool has_one = false;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (this->vm || elem_mask(v0, i)){\n                                uint64_t res = 0;\n                                if (!has_one && !vs2_lsb) {\n                                    res = 1;\n                                } else if (!has_one && vs2_lsb) {\n                                    has_one = true;\n                                    res = 1;\n                                }\n                                Vd_ub[i/8] = ASSIGN_VD_BIT(i, res);\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# ViotaFormat::viota_m((['\n                        if (this->vm || elem_mask(v0, ei)) {\n                            Vd_vu[i] = *cnt;\n                            if (elem_mask(Vs2_vu, ei)) {\n                                *cnt = *cnt+1;\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# VectorIntFormat::vid_v((['\n                        Vd_vu[i] = ei;\n                    ', 'OPMVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# VectorCompressFormat::vcompress_vm(['\n                        static uint64_t vcompress_cnt;\n                        static uint64_t vcompress_buf[65536];\n                        if(this->microIdx == 0) {\n                            vcompress_cnt = 0;\n                        }\n                        for (uint32_t i = 0; i < microVl; i++) {\n                            uint32_t num_regs = vtype_regs_per_group(vtype);\n                            uint32_t ei = i + num_elements_reg(vtype, vlen) *\n                                (this->microIdx % num_regs);\n                            if (elem_mask(Vs1_vu, ei) &&\n                                this->microIdx < num_regs) {\n                                vcompress_buf[vcompress_cnt] = Vs2_vu[i];\n                                Vd_vu[i] = vcompress_buf[vcompress_cnt];\n                                vcompress_cnt ++;\n                            }\n                            if (ei < vcompress_cnt &&\n                                this->microIdx >= num_regs) {\n                                Vd_vu[i] = vcompress_buf[ei];\n                            }\n                        }\n                    ', 'OPMVV', 'SimdMiscOp'],{})


# VectorMaskFormat::vmandn_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) & !elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmand_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) & elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) | elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmxor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) ^ elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmorn_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) | !elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmnand_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            !(elem_mask(Vs2_vu, i) & elem_mask(Vs1_vu, i)));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmnor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            !(elem_mask(Vs2_vu, i) | elem_mask(Vs1_vu, i)));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmxnor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            !(elem_mask(Vs2_vu, i) ^ elem_mask(Vs1_vu, i)));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorIntFormat::vdivu_vv(['\n                        Vd_vu[i] = divu_vu(Vs2_vu[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


# VectorIntFormat::vdiv_vv(['\n                        Vd_vi[i] = div_vi(Vs2_vi[i], Vs1_vi[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


# VectorIntFormat::vremu_vv(['\n                        Vd_vu[i] = remu_vu(Vs2_vu[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


# VectorIntFormat::vrem_vv(['\n                        Vd_vi[i] = rem_vi(Vs2_vi[i], Vs1_vi[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


# VectorIntFormat::vmulhu_vv(['\n                        Vd_vu[i] = mulhu_vu(Vs2_vu[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vmul_vv(['\n                        Vd_vi[i] = Vs2_vi[i] * Vs1_vi[i];\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vmulhsu_vv(['\n                        Vd_vi[i] = mulhsu_vi(Vs2_vi[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vmulh_vv(['\n                        Vd_vi[i] = mulh_vi(Vs2_vi[i], Vs1_vi[i]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vmadd_vv(['\n                        Vd_vi[i] = Vs3_vi[i] * Vs1_vi[i] + Vs2_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntFormat::vnmsub_vv(['\n                        Vd_vi[i] = -(Vs3_vi[i] * Vs1_vi[i]) + Vs2_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntFormat::vmacc_vv(['\n                        Vd_vi[i] = Vs2_vi[i] * Vs1_vi[i] + Vs3_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntFormat::vnmsac_vv(['\n                        Vd_vi[i] = -(Vs2_vi[i] * Vs1_vi[i]) + Vs3_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwaddu_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset])\n                                + vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwadd_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                + vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsubu_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset])\n                                - vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsub_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                - vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwaddu_wv(['\n                        Vd_vwu[i] = Vs2_vwu[i] + vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwadd_wv(['\n                        Vd_vwi[i] = Vs2_vwi[i] + vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsubu_wv(['\n                        Vd_vwu[i] = Vs2_vwu[i] - vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsub_wv(['\n                        Vd_vwi[i] = Vs2_vwi[i] - vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwmulu_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset])\n                                * vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmulsu_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                * vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmul_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                * vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmaccu_vv(['\n                        Vd_vwu[i] = vwu(Vs1_vu[i + offset])\n                                * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwu[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmacc_vv(['\n                        Vd_vwi[i] = vwi(Vs1_vi[i + offset])\n                                * vwi(Vs2_vi[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmaccsu_vv(['\n                        Vd_vwi[i] = vwi(Vs1_vi[i + offset])\n                                * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vadd_vi(['\n                        Vd_vi[i] = Vs2_vi[i] + (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntFormat::vrsub_vi(['\n                        Vd_vi[i] = (vi)sext_5(SIMM5) - Vs2_vi[i];\n                    ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntFormat::vand_vi(['\n                        Vd_vi[i] = Vs2_vi[i] & (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAluOp'],{})


# VectorIntFormat::vor_vi(['\n                        Vd_vi[i] = Vs2_vi[i] | (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAluOp'],{})


# VectorIntFormat::vxor_vi(['\n                        Vd_vi[i] = Vs2_vi[i] ^ (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAluOp'],{})


# VectorGatherFormat::vrgather_vi((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        uint64_t zextImm = rvZext(SIMM5);\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint64_t idx = zextImm - vs2_elems * vs2_idx;\n                            if (zextImm >= vlmax)\n                                Vd_vu[i] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVI', 'SimdMiscOp'], {}))


# VectorSlideUpVIFormat::vslideup_vi((['\n                    int offset = (int)(uint64_t)(SIMM5);\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    RiscvISA::vreg_t old_vd;\n                    xc->getRegOperand(this, oldDstIdx, &old_vd);\n                    tmp_d0 = old_vd;\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVI', 'SimdMiscOp'], {}))


# VectorSlideDownVIFormat::vslidedown_vi((['\n                    int offset = (int)(uint64_t)(SIMM5);\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVI', 'SimdMiscOp'], {}))


# VectorIntFormat::vadc_vim(['\n                            Vd_vi[i] = Vs2_vi[i] +\n                                (vi)sext_5(SIMM5) + elem_mask(v0, ei);\n                        ', 'OPIVI', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vror_vi(['\n                        uint64_t shamt = SIMM5 | (BIT26 << 5);\n                        Vd_vu[i] =   (Vs2_vu[i] >> (shamt & (sew - 1)))\n                                   | (Vs2_vu[i] <<\n                                        ((sew - shamt) & (sew - 1)));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vmerge_vim(['\n                            Vd_vi[i] = elem_mask(v0, ei)\n                                    ? (vi)sext_5(SIMM5)\n                                    : Vs2_vi[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# VectorIntFormat::vmv_v_i(['\n                            Vd_vi[i] = (vi)sext_5(SIMM5);\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# VectorIntVxsatFormat::vsaddu_vi(['\n                        Vd_vu[i] = sat_addu_vu(Vs2_vu[i], (vu)sext_5(SIMM5),\n                            vxsatptr);\n                    ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsadd_vi(['\n                        Vd_vi[i] = sat_add_vi(Vs2_vi[i], (vi)sext_5(SIMM5),\n                            vxsatptr);\n                    ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntFormat::vsll_vi(['\n                        Vd_vu[i] = Vs2_vu[i] << ((vu)SIMM5 & (sew - 1) & 0x1f);\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vsrl_vi(['\n                        Vd_vu[i] = Vs2_vu[i] >> ((vu)SIMM5 & (sew - 1) & 0x1f);\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vssrl_vi(['\n                        int sh = SIMM5 & (vtype_SEW(vtype) - 1);\n                        __uint128_t res = Vs2_vu[i];\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , sh) >> sh;\n\n                        Vd_vu[i] = res;\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vsra_vi(['\n                        Vd_vi[i] = Vs2_vi[i] >> ((vu)SIMM5 & (sew - 1) & 0x1f);\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vssra_vi(['\n                        int sh = SIMM5 & (sew - 1);\n                        __int128_t val = Vs2_vi[i];\n\n                        val = int_rounding___int128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vi[i] = val >> sh;\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VMvWholeFormat::vmv1r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# VMvWholeFormat::vmv2r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# VMvWholeFormat::vmv4r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# VMvWholeFormat::vmv8r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmadc_vim(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], (vi)sext_5(SIMM5),\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmadc_vi(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], (vi)sext_5(SIMM5)));\n                        ', 'OPIVI', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmseq_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] == (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsne_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] != (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsleu_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] <= (vu)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsle_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] <= (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsgtu_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] > (vu)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsgt_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] > (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntNarrowingFormat::vnsrl_wi(['\n                        Vd_vu[i + offset] = (vu)(Vs2_vwu[i] >>\n                                            ((vwu)SIMM5 & (sew * 2 - 1)));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnsra_wi(['\n                        Vd_vi[i + offset] = (vi)(Vs2_vwi[i] >>\n                                            ((vwu)SIMM5 & (sew * 2 - 1)));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnclipu_wi(['\n                        vu max = std::numeric_limits_vu::max();\n                        uint64_t sign_mask =\n                            std::numeric_limits_uint64_t::max() << sew;\n                        __uint128_t res = Vs2_vwu[i];\n                        unsigned shift = VS1 & ((sew * 2) - 1);\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res & sign_mask) {\n                            // TODO: vxsat\n                            res = max;\n                        }\n\n                        Vd_vu[i + offset] = (vu)res;\n                    ', 'OPIVI', 'SimdCvtOp'],{})


# VectorIntNarrowingFormat::vnclip_wi(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        __int128_t res = Vs2_vwi[i];\n                        unsigned shift = VS1 & ((sew * 2) - 1);\n\n                        res = int_rounding___int128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res < min) {\n                            res = min;\n                            // TODO: vxsat\n                        } else if (res > max) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vi[i + offset] = (vi)res;\n                    ', 'OPIVI', 'SimdCvtOp'],{})


# VectorIntWideningFormat::vwsll_vi(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) <<\n                            (vwu(SIMM5) & ((vwu(sew) << 1) - 1));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vadd_vx(['\n                        Vd_vu[i] = Vs2_vu[i] + Rs1_vu;\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntFormat::vandn_vx(['\n                        Vd_vu[i] = Vs2_vu[i] & (~Rs1_vu);\n                    ', 'OPIVX', 'SimdAluOp'],{})


# VectorIntFormat::vsub_vx(['\n                        Vd_vu[i] = Vs2_vu[i] - Rs1_vu;\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntFormat::vrsub_vx(['\n                        Vd_vu[i] = Rs1_vu - Vs2_vu[i];\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntFormat::vminu_vx(['\n                        Vd_vu[i] = std::min(Vs2_vu[i], Rs1_vu);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntFormat::vmin_vx(['\n                        Vd_vi[i] = std::min(Vs2_vi[i], Rs1_vi);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntFormat::vmaxu_vx(['\n                        Vd_vu[i] = std::max(Vs2_vu[i], Rs1_vu);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntFormat::vmax_vx(['\n                        Vd_vi[i] = std::max(Vs2_vi[i], Rs1_vi);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntFormat::vand_vx(['\n                        Vd_vu[i] = Vs2_vu[i] & Rs1_vu;\n                    ', 'OPIVX', 'SimdAluOp'],{})


# VectorIntFormat::vor_vx(['\n                        Vd_vu[i] = Vs2_vu[i] | Rs1_vu;\n                    ', 'OPIVX', 'SimdAluOp'],{})


# VectorIntFormat::vxor_vx(['\n                        Vd_vu[i] = Vs2_vu[i] ^ Rs1_vu;\n                    ', 'OPIVX', 'SimdAluOp'],{})


# VectorSlideUpFormat::vslideup_vx((['\n                    int offset = (int)Rs1_vu;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorSlideDownFormat::vslidedown_vx((['\n                    int offset = (int)Rs1_vu;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorGatherFormat::vrgather_vx((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        uint64_t zextRs1 = rvZext(Rs1);\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint64_t idx = zextRs1 - vs2_elems * vs2_idx;\n                            if (zextRs1 >= vlmax)\n                                Vd_vu[i] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorIntFormat::vadc_vxm(['\n                            Vd_vi[i] = Vs2_vi[i] + Rs1_vi + elem_mask(v0, ei);\n                        ', 'OPIVX', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vsbc_vxm(['\n                            Vd_vi[i] = Vs2_vi[i] - Rs1_vi - elem_mask(v0, ei);\n                        ', 'OPIVX', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vror_vx(['\n                        Vd_vu[i] =   (Vs2_vu[i] >> (Rs1_vu & (sew - 1)))\n                                   | (Vs2_vu[i] <<\n                                        ((sew - Rs1_vu) & (sew - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vrol_vx(['\n                        Vd_vu[i] =   (Vs2_vu[i] << (Rs1_vu & (sew - 1)))\n                                   | (Vs2_vu[i] >>\n                                        ((sew - Rs1_vu) & (sew - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vmerge_vxm(['\n                            Vd_vu[i] = elem_mask(v0, ei) ? Rs1_vu : Vs2_vu[i];\n                        ', 'OPIVX', 'SimdMiscOp'],{})


# VectorIntFormat::vmv_v_x(['\n                                Vd_vu[i] = Rs1_vu;\n                            ', 'OPIVX', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntVxsatFormat::vsaddu_vx(['\n                        Vd_vu[i] = sat_addu_vu(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsadd_vx(['\n                        Vd_vu[i] = sat_add_vi(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vssubu_vx(['\n                        Vd_vu[i] = sat_subu_vu(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vssub_vx(['\n                        Vd_vu[i] = sat_sub_vi(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsmul_vx(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        bool overflow = Rs1_vi == Vs2_vi[i] && Rs1_vi == min;\n                        __int128_t result =\n                            (__int128_t)Rs1_vi * (__int128_t)Vs2_vi[i];\n                        result = int_rounding___uint128_t(\n                            result, 0 , sew - 1);\n                        result = result >> (sew - 1);\n                        if (overflow) {\n                            result = max;\n                            *vxsatptr = true;\n                        }\n\n                        Vd_vi[i] = (vi)result;\n                    ', 'OPIVX', 'SimdMultOp'],{})


# VectorIntFormat::vsll_vx(['\n                        Vd_vu[i] = Vs2_vu[i] << (Rs1_vu & (sew - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vsrl_vx(['\n                        Vd_vu[i] = Vs2_vu[i] >> (Rs1_vu & (sew - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vsra_vx(['\n                        Vd_vi[i] = Vs2_vi[i] >> (Rs1_vu & (sew - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vssrl_vx(['\n                        int sh = Rs1_vu & (sew - 1);\n                        __uint128_t val = Vs2_vu[i];\n\n                        val = int_rounding___uint128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vu[i] = val >> sh;\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vssra_vx(['\n                        int sh = Rs1_vu & (sew - 1);\n                        __int128_t val = Vs2_vi[i];\n\n                        val = int_rounding___int128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vi[i] = val >> sh;\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnsrl_wx(['\n                        Vd_vu[i + offset] = (vu)(Vs2_vwu[i] >>\n                                            ((vwu)Rs1_vu & (sew * 2 - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnsra_wx(['\n                        Vd_vi[i + offset] = (vi)(Vs2_vwi[i] >>\n                                            ((vwu)Rs1_vu & (sew * 2 - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnclipu_wx(['\n                        vu max = std::numeric_limits_vu::max();\n                        uint64_t sign_mask =\n                            std::numeric_limits_uint64_t::max() << sew;\n                        __uint128_t res = Vs2_vwu[i];\n                        unsigned shift = Rs1_vu & ((sew * 2) - 1);\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res & sign_mask) {\n                            // TODO: vxsat\n                            res = max;\n                        }\n\n                        Vd_vu[i + offset] = (vu)res;\n                    ', 'OPIVX', 'SimdCvtOp'],{})


# VectorIntNarrowingFormat::vnclip_wx(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        __int128_t res = Vs2_vwi[i];\n                        unsigned shift = Rs1_vi & ((sew * 2) - 1);\n\n                        res = int_rounding___int128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res < min) {\n                            res = min;\n                            // TODO: vxsat\n                        } else if (res > max) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vi[i + offset] = (vi)res;\n                    ', 'OPIVX', 'SimdCvtOp'],{})


# VectorIntMaskFormat::vmadc_vxm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], Rs1_vi,\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmadc_vx(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], Rs1_vi));\n                        ', 'OPIVX', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmsbc_vxm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Rs1_vi,\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmsbc_vx(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Rs1_vi));\n                        ', 'OPIVX', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmseq_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] == Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsne_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] != Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsltu_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] < Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmslt_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] < Rs1_vi));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsleu_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] <= Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsle_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] <= Rs1_vi));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsgtu_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] > Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsgt_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] > Rs1_vi));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntWideningFormat::vwsll_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) <<\n                            (vwu(Rs1_vu) & ((vwu(sew) << 1) - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatFormat::vfadd_vf(['\n                        auto fd = fadd_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatFormat::vfsub_vf(['\n                        auto fd = fsub_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatFormat::vfmin_vf(['\n                        auto fd = fmin_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatFormat::vfmax_vf(['\n                        auto fd = fmax_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                            Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatFormat::vfsgnj_vf(['\n                        Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                             ftype_freg_et(freg(Fs1_bits)),\n                                             false, false).v;\n                    ', 'OPFVF', 'SimdFloatExtOp'],{})


# VectorFloatFormat::vfsgnjn_vf(['\n                        Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                             ftype_freg_et(freg(Fs1_bits)),\n                                             true, false).v;\n                    ', 'OPFVF', 'SimdFloatExtOp'],{})


# VectorFloatFormat::vfsgnjx_vf(['\n                        Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                             ftype_freg_et(freg(Fs1_bits)),\n                                             false, true).v;\n                    ', 'OPFVF', 'SimdFloatExtOp'],{})


# VectorFloatSlideUpFormat::vfslide1up_vf((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                    if (vdIdx == 0) {\n                        if (this->vm || elem_mask(v0, 0)) {\n                            auto fd = ftype_freg_et(freg(Fs1_bits));\n                            Vd_vu[0] = fd.v;\n                        }\n                    }\n                ', 'OPFVF', 'SimdMiscOp'], {}))


# VectorFloatSlideDownFormat::vfslide1down_vf((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                    if (lastUop) {\n                        if (this->vm || elem_mask(v0,\n                            vdWindowLeft + microVl - 1)) {\n                            auto fd = ftype_freg_et(freg(Fs1_bits));\n                            Vd_vu[microVl - 1] = fd.v;\n                        }\n                    }\n                ', 'OPFVF', 'SimdMiscOp'], {}))


# VectorNonSplitFormat::vfmv_s_f((['\n                            if (this->vl) {\n                                auto fd = ftype_freg_et(freg(Fs1_bits));\n                                Vd_vu[0] = fd.v;\n                            }\n                        ', 'OPFVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorFloatFormat::vfmerge_vfm(['\n                            Vd_vu[i] = elem_mask(v0, ei)\n                                    ? ftype_freg_et(freg(Fs1_bits)).v\n                                    : Vs2_vu[i];\n                        ', 'OPFVF', 'SimdMiscOp'],{})


# VectorFloatFormat::vfmv_v_f(['\n                            auto fd = ftype_freg_et(freg(Fs1_bits));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVF', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatMaskFormat::vmfeq_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            feq_et(ftype_et(Vs2_vu[i]),\n                                    ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfle_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            fle_et(ftype_et(Vs2_vu[i]),\n                                    ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmflt_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            flt_et(ftype_et(Vs2_vu[i]),\n                                    ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfne_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            !feq_et(ftype_et(Vs2_vu[i]),\n                                     ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfgt_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            flt_et(ftype_freg_et(freg(Fs1_bits)),\n                                    ftype_et(Vs2_vu[i])));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfge_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            fle_et(ftype_freg_et(freg(Fs1_bits)),\n                                    ftype_et(Vs2_vu[i])));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatFormat::vfdiv_vf(['\n                        auto fd = fdiv_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatDivOp'],{})


# VectorFloatFormat::vfrdiv_vf(['\n                        auto fd = fdiv_et(ftype_freg_et(freg(Fs1_bits)),\n                                           ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatDivOp'],{})


# VectorFloatFormat::vfmul_vf(['\n                        auto fd = fmul_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultOp'],{})


# VectorFloatFormat::vfrsub_vf(['\n                        auto fd = fsub_et(ftype_freg_et(freg(Fs1_bits)),\n                                           ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatFormat::vfmadd_vf(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmadd_vf(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmsub_vf(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmsub_vf(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmacc_vf(['\n                        auto fd = fmadd_et(ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]),\n                                            ftype_et(Vs3_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmacc_vf(['\n                        auto fd = fmadd_et(\n                            fneg(ftype_freg_et(freg(Fs1_bits))),\n                            ftype_et(Vs2_vu[i]),\n                            fneg(ftype_et(Vs3_vu[i]))\n                        );\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmsac_vf(['\n                        auto fd = fmadd_et(ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]),\n                                            fneg(ftype_et(Vs3_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmsac_vf(['\n                        auto fd = fmadd_et(\n                            fneg(ftype_freg_et(freg(Fs1_bits))),\n                            ftype_et(Vs2_vu[i]),\n                            ftype_et(Vs3_vu[i])\n                        );\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwadd_vf(['\n                        auto fd = fadd_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwsub_vf(['\n                        auto fd = fsub_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwadd_wf(['\n                        auto fd = fadd_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwsub_wf(['\n                        auto fd = fsub_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwmul_vf(['\n                        auto fd = fmul_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultOp'],{})


# VectorFloatWideningFormat::vfwmacc_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_freg_et(freg(Fs1_bits))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwnmacc_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_freg_et(freg(Fs1_bits)))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwmsac_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_freg_et(freg(Fs1_bits))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwnmsac_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_freg_et(freg(Fs1_bits)))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vaaddu_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] + Rs1_vu;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntFormat::vaadd_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] + Rs1_vi;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntFormat::vclmul_vx(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Rs1_vu;\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 0; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 << j;\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vclmulh_vx(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Rs1_vu;\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 1; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 >> (64-j);\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorSlide1UpFormat::vslide1up_vx((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                    if (vdIdx == 0) {\n                        if (this->vm || elem_mask(v0, 0)) {\n                            Vd_vu[0] = Rs1_vu;\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorSlide1DownFormat::vslide1down_vx((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                    if (lastUop) {\n                        if (this->vm || elem_mask(v0,\n                            vdWindowLeft + microVl - 1)) {\n                            Vd_vu[microVl - 1] = Rs1_vu;\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorNonSplitFormat::vmv_s_x((['\n                            if (this->vl) {\n                                Vd_vu[0] = Rs1_vu;\n                            }\n                        ', 'OPMVX', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntFormat::vasubu_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] - Rs1_vu;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntFormat::vasub_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] - Rs1_vi;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntFormat::vdivu_vx(['\n                        Vd_vu[i] = divu_vu(Vs2_vu[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdDivOp'],{})


# VectorIntFormat::vdiv_vx(['\n                        Vd_vi[i] = div_vi(Vs2_vi[i], Rs1_vi);\n                    ', 'OPMVX', 'SimdDivOp'],{})


# VectorIntFormat::vremu_vx(['\n                        Vd_vu[i] = remu_vu(Vs2_vu[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdDivOp'],{})


# VectorIntFormat::vrem_vx(['\n                        Vd_vi[i] = rem_vi(Vs2_vi[i], Rs1_vi);\n                    ', 'OPMVX', 'SimdDivOp'],{})


# VectorIntFormat::vmulhu_vx(['\n                        Vd_vu[i] = mulhu_vu(Vs2_vu[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vmul_vx(['\n                        Vd_vi[i] = Vs2_vi[i] * Rs1_vi;\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vmulhsu_vx(['\n                        Vd_vi[i] = mulhsu_vi(Vs2_vi[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vmulh_vx(['\n                        Vd_vi[i] = mulh_vi(Vs2_vi[i], Rs1_vi);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vmadd_vx(['\n                        Vd_vi[i] = Vs3_vi[i] * Rs1_vi + Vs2_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntFormat::vnmsub_vx(['\n                        Vd_vi[i] = -(Vs3_vi[i] * Rs1_vi) + Vs2_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntFormat::vmacc_vx(['\n                        Vd_vi[i] = Vs2_vi[i] * Rs1_vi + Vs3_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntFormat::vnmsac_vx(['\n                        Vd_vi[i] = -(Vs2_vi[i] * Rs1_vi) + Vs3_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwaddu_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) + vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwadd_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) + vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsubu_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) - vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsub_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) - vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwaddu_wx(['\n                        Vd_vwu[i] = Vs2_vwu[i] + vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwadd_wx(['\n                        Vd_vwi[i] = Vs2_vwi[i] + vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsubu_wx(['\n                        Vd_vwu[i] = Vs2_vwu[i] - vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsub_wx(['\n                        Vd_vwi[i] = Vs2_vwi[i] - vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwmulu_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) * vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmulsu_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) * vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmul_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) * vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmaccu_vx(['\n                        Vd_vwu[i] = vwu(Rs1_vu) * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwu[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmacc_vx(['\n                        Vd_vwi[i] = vwi(Rs1_vi) * vwi(Vs2_vi[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmaccus_vx(['\n                        Vd_vwi[i] = vwu(Rs1_vu) * vwi(Vs2_vi[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmaccsu_vx(['\n                        Vd_vwi[i] = vwi(Rs1_vi) * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# Unknown::unknown(([], {}))

# VConfOp::vsetvli(['\n                        uint64_t rd_bits = RD;\n                        uint64_t rs1_bits = RS1;\n                        uint64_t requested_vl = Rs1_ud;\n                        uint64_t requested_vtype = zimm11;\n                        uint32_t vlmax = getVlmax(Vtype, vlen);\n                        uint32_t current_vl = VL;\n                    ', '\n                        Rd_ud = new_vl;\n                        VL = new_vl;\n                        Vtype = new_vtype;\n                        IsVset = true;\n                    ', 'VSetVlDeclare', 'VSetVliBranchTarget', 'SimdConfigOp', 'IsUncondControl', 'IsIndirectControl'],{})

# CPP: //
# CPP: // Static instruction class for "vsetvli".
# CPP: //
# CPP: class Vsetvli : public VConfOp
# CPP:     {
# CPP: private:
# reg_idx arrays: 1 src, 1 dest
# CPP:         VTYPE getNewVtype(VTYPE, VTYPE) const
# CPP:         uint32_t getNewVL(
# CPP:             uint32_t, uint32_t, uint32_t, uint64_t, uint64_t) const
# CPP: public:
# CPP:         /// Constructor.
# CPP:         Vsetvli(ExtMachInst mach_inst, uint32_t elen, uint32_t vlen)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         using VConfOp::generateDisassembly
# CPP:     }
# VConfOp::vsetvl(['\n                            uint64_t rd_bits = RD;\n                            uint64_t rs1_bits = RS1;\n                            uint64_t requested_vl = Rs1_ud;\n                            uint64_t requested_vtype = Rs2_ud;\n                            uint32_t vlmax = getVlmax(Vtype, vlen);\n                            uint32_t current_vl = VL;\n                        ', '\n                            Rd_ud = new_vl;\n                            VL = new_vl;\n                            Vtype = new_vtype;\n                            IsVset = true;\n                        ', 'VSetVlDeclare', 'VSetVlBranchTarget', 'SimdConfigOp', 'IsUncondControl', 'IsIndirectControl'],{})

# CPP: //
# CPP: // Static instruction class for "vsetvl".
# CPP: //
# CPP: class Vsetvl : public VConfOp
# CPP:     {
# CPP: private:
# reg_idx arrays: 2 src, 1 dest
# CPP:         VTYPE getNewVtype(VTYPE, VTYPE) const
# CPP:         uint32_t getNewVL(
# CPP:             uint32_t, uint32_t, uint32_t, uint64_t, uint64_t) const
# CPP: public:
# CPP:         /// Constructor.
# CPP:         Vsetvl(ExtMachInst mach_inst, uint32_t elen, uint32_t vlen)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         using VConfOp::generateDisassembly
# CPP:     }
# VConfOp::vsetivli(['\n                            uint64_t rd_bits = RD;\n                            uint64_t rs1_bits = -1;\n                            uint64_t requested_vl = uimm;\n                            uint64_t requested_vtype = zimm10;\n                            uint32_t vlmax = getVlmax(Vtype, vlen);\n                            uint32_t current_vl = VL;\n                        ', '\n                            Rd_ud = new_vl;\n                            VL = new_vl;\n                            Vtype = new_vtype;\n                            IsVset = true;\n                        ', 'VSetiVliDeclare', 'VSetiVliBranchTarget', 'SimdConfigOp', 'IsUncondControl', 'IsDirectControl'],{})

# CPP: //
# CPP: // Static instruction class for "vsetivli".
# CPP: //
# CPP: class Vsetivli : public VConfOp
# CPP:     {
# CPP: private:
# reg_idx arrays: 0 src, 1 dest
# CPP:         VTYPE getNewVtype(VTYPE, VTYPE) const
# CPP:         uint32_t getNewVL(
# CPP:             uint32_t, uint32_t, uint32_t, uint64_t, uint64_t) const
# CPP: public:
# CPP:         /// Constructor.
# CPP:         Vsetivli(ExtMachInst mach_inst, uint32_t elen, uint32_t vlen)
# CPP:         Fault execute(ExecContext *, trace::InstRecord *) const override
# CPP:         std::unique_ptr_PCStateBase branchTarget(
# CPP:                 const PCStateBase &branch_pc) const override
# CPP:         using StaticInst::branchTarget
# CPP:         using VConfOp::generateDisassembly
# CPP:     }
# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# BOp::beq(['\n                    if (rvSext(Rs1) == rvSext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
class Beq(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, branch_pc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "beq"


# BOp::bne(['\n                    if (rvSext(Rs1) != rvSext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
class Bne(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, branch_pc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "bne"


# BOp::blt(['\n                    if (rvSext(Rs1_sd) < rvSext(Rs2_sd)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
class Blt(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, branch_pc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "blt"


# BOp::bge(['\n                    if (rvSext(Rs1_sd) >= rvSext(Rs2_sd)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
class Bge(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, branch_pc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "bge"


# BOp::bltu(['\n                    if (rvZext(Rs1) < rvZext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
class Bltu(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, branch_pc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "bltu"


# BOp::bgeu(['\n                    if (rvZext(Rs1) >= rvZext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
class Bgeu(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, branch_pc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "bgeu"


# Unknown::unknown(([], {}))


# Jump::jalr((['\n                Rd = rvSext(NPC);\n                NPC = rvSext((imm + Rs1) & (~0x1));\n            ', 'IsIndirectControl', 'IsUncondControl'], {}))
class Jalr(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, tc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "jalr"


# Unknown::unknown(([], {}))


# JOp::jal((['\n            Rd = rvSext(NPC);\n            NPC = rvSext(PC + imm);\n        ', 'IsDirectControl', 'IsUncondControl'], {}))
class Jal(ImmOp_int64_t):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, branch_pc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "jal"


class Ecall(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "ecall"


# SystemOp::ebreak(['\n                            return executeEBreakOrSemihosting(xc);\n                        ', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
class Ebreak(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "ebreak"


# Unknown::unknown(([], {}))


class Sret(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sret"


class Wfi(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "wfi"


# Unknown::unknown(([], {}))


class Sfence_vma(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sfence_vma"


# SystemOp::sinval_vvma(['\n                        warn("sinval_vvma not implemented");\n                    ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
class Sinval_vvma(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sinval_vvma"


# SystemOp::sfence_w_inval(['\n                            warn("sfence_w_inval not implemented");\n                        ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
class Sfence_w_inval(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sfence_w_inval"


# SystemOp::sfence_inval_ir(['\n                            warn("sfence_inval_ir not implemented");\n                        ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
class Sfence_inval_ir(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "sfence_inval_ir"


# Unknown::unknown(([], {}))


class Hfence_vvma(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "hfence_vvma"


# SystemOp::hinval_vvma(['\n                        warn("hinval_vvma not implemented");\n                    ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
class Hinval_vvma(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "hinval_vvma"


class Mret(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "mret"


class Mnret(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "mnret"


class Hfence_gvma(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "hfence_gvma"


# Unknown::unknown(([], {}))


# SystemOp::hinval_gvma(['\n                            warn("hinval_gvma unimplemented");\n                        ', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
class Hinval_gvma(SystemOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "hinval_gvma"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# CSROp::csrrw(['\n                    Rd = rvSext(data);\n                    data = rvZext(Rs1);\n                ', 'RD != 0', 'true', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
class Csrrw(CSROp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "csrrw"


# CSROp::csrrs(['\n                    Rd = rvSext(data);\n                    data = rvZext(data | Rs1);\n                ', 'true', 'RS1 != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
class Csrrs(CSROp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "csrrs"


# CSROp::csrrc(['\n                    Rd = rvSext(data);\n                    data = rvZext(data & ~Rs1);\n                ', 'true', 'RS1 != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
class Csrrc(CSROp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "csrrc"


# CSROp::csrrwi(['\n                    Rd = rvSext(data);\n                    data = rvZext(uimm);\n                ', 'RD != 0', 'true', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
class Csrrwi(CSROp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "csrrwi"


# CSROp::csrrsi(['\n                    Rd = rvSext(data);\n                    data = rvZext(data | uimm);\n                ', 'true', 'uimm != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
class Csrrsi(CSROp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "csrrsi"


# CSROp::csrrci(['\n                    Rd = rvSext(data);\n                    data = rvZext(data & ~uimm);\n                ', 'true', 'uimm != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
class Csrrci(CSROp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "csrrci"


# HyperLoad::hlv_b((['\n                        Rd_sd = Mem_sb;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
class Hlv_b(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# HyperLoad::hlv_bu((['\n                        Rd = Mem_ub;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
class Hlv_bu(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))


# HyperStore::hsv_b((['\n                    Mem_ub = Rs2_ub;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
class Hsv_b(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# HyperLoad::hlv_h((['\n                        Rd_sd = Mem_sh;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
class Hlv_h(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# HyperLoad::hlv_hu((['\n                        Rd = Mem_uh;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
class Hlv_hu(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# HyperLoad::hlvx_hu((['\n                        Rd = Mem_uh;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT', 'ARCH_BITS & XlateFlags::HLVX']}))
class Hlvx_hu(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))


# HyperStore::hsv_h((['\n                        Mem_uh = Rs2_uh\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
class Hsv_h(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# HyperLoad::hlv_w((['\n                        Rd_sd = Mem_sw;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
class Hlv_w(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# HyperLoad::hlv_wu((['\n                        Rd = Mem_uw;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
class Hlv_wu(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# HyperLoad::hlvx_wu((['\n                        Rd = Mem_uw;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT', 'ARCH_BITS & XlateFlags::HLVX']}))
class Hlvx_wu(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))


# HyperStore::hsv_w((['\n                    Mem_uw = Rs2_uw;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
class Hsv_w(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# HyperLoad::hlv_d((['\n                    Rd_sd = Mem_sd;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
class Hlv_d(Load):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# HyperStore::hsv_d((['\n                    Mem_ud = Rs2_ud;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
class Hsv_d(Store):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# M5Op::M5Op(([], {}))
class M5Op(PseudoOp):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "M5Op"


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# CompressedLoad::c_fld(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Fp2_bits = Mem;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})

# Unknown::unknown(([], {}))

# CompressedLoad::c_lw(['\n                offset = CIMM2<1:1> << 2 |\n                         CIMM3 << 3 |\n                         CIMM2<0:0> << 6;\n            ', '\n                Rp2_sd = Mem_sw;\n            ', '\n                EA = rvSext(Rp1 + offset);\n            '],{})

# CompressedLoad::c_flw(['\n                    offset = CIMM2<1:1> << 2 |\n                             CIMM3 << 3 |\n                             CIMM2<0:0> << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd = freg(f32(Mem_uw));\n                    Fp2_bits = fd.v;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})

# CompressedLoad::c_ld(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    Rp2_sd = Mem_sd;\n                ', '\n                    EA = Rp1 + offset;\n                '],{})

# Unknown::unknown(([], {}))

# CompressedLoad::c_lbu(['\n                    offset = (CIMM2<0:0> << 1) | CIMM2<1:1>;\n                ', '\n                    Rp2 = Mem_ub;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})

# CompressedLoad::c_lhu(['\n                        offset = CIMM2<0:0> << 1;\n                    ', '\n                        Rp2 = Mem_uh;\n                    ', '\n                        EA = rvSext(Rp1 + offset);\n                    '],{})

# CompressedLoad::c_lh(['\n                        offset = CIMM2<0:0> << 1;\n                    ', '\n                        Rp2_sd = Mem_sh;\n                    ', '\n                        EA = rvSext(Rp1 + offset);\n                    '],{})

# Unknown::unknown(([], {}))

# CompressedStore::c_sb(['\n                    offset = (CIMM2<0:0> << 1) | CIMM2<1:1>;\n                ', '\n                    Mem_ub = Rp2_ub;\n                '],{'ea_code': '\n                    EA = rvSext(Rp1 + offset);\n                '})

# CompressedStore::c_sh(['\n                    offset = (CIMM2<0:0> << 1);\n                ', '\n                    Mem_uh = Rp2_uh;\n                '],{'ea_code': '\n                    EA = rvSext(Rp1 + offset);\n                '})

# Unknown::unknown(([], {}))

# CompressedStore::c_fsd(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Mem = Fp2_bits;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})

# Unknown::unknown(([], {}))

# CompressedStore::c_sw(['\n                offset = CIMM2<1:1> << 2 |\n                         CIMM3 << 3 |\n                         CIMM2<0:0> << 6;\n            ', '\n                Mem_uw = Rp2_uw;\n            '],{'ea_code': '\n                EA = rvSext(Rp1 + offset);\n            '})

# CompressedStore::c_fsw(['\n                    offset = CIMM2<1:1> << 2 |\n                             CIMM3 << 3 |\n                             CIMM2<0:0> << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uw = unboxF32(boxF32(Fp2_bits));\n                ', '\n                    EA = rvSext(Rp1_uw + offset);\n                '],{})

# CompressedStore::c_sd(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    Mem_ud = Rp2_ud;\n                ', '\n                    EA = Rp1 + offset;\n                '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# CIOp::c_addi((['\n            imm = sext_6(CIMM5 | (CIMM1 << 5));\n        ', '\n            if ((RC1 == 0) != (imm == 0)) {\n                if (RC1 == 0) {\n                    // imm != 0 is HINT\n                } else {\n                    // imm == 0 is HINT\n                }\n            }\n            Rc1_sd = rvSext(Rc1_sd + imm);\n        '], {}))

# CJOp::c_jal((['\n                ra = rvSext(NPC);\n                NPC = rvSext(PC + imm);\n            ', 'IsDirectControl', 'IsUncondControl', 'IsCall'], {}))


# Unknown::unknown(([], {}))

# CIOp::c_li((['\n            imm = sext_6(CIMM5 | (CIMM1 << 5));\n        ', '\n            // RC1 == 0 is HINT\n            Rc1_sd = imm;\n        '], {}))


# CIOp::c_andi(['\n                    imm = CIMM5;\n                    if (CIMM1 > 0)\n                        imm |= ~((uint64_t)0x1F);\n                ', '\n                    Rp1 = rvSext(Rp1 & imm);\n                ', 'uint64_t'],{})

# CompressedROp::c_sub(['\n                            Rp1 = rvSext(Rp1 - Rp2);\n                        '],{})

# CompressedROp::c_xor(['\n                            Rp1 = rvSext(Rp1 ^ Rp2);\n                        '],{})

# CompressedROp::c_or(['\n                            Rp1 = rvSext(Rp1 | Rp2);\n                        '],{})

# CompressedROp::c_and(['\n                            Rp1 = rvSext(Rp1 & Rp2);\n                        '],{})

# Unknown::unknown(([], {}))

# CompressedROp::c_subw(['\n                                Rp1_sd = (int32_t)Rp1_sd - Rp2_sw;\n                            '],{})

# Unknown::unknown(([], {}))

# CompressedROp::c_addw(['\n                                Rp1_sd = (int32_t)Rp1_sd + Rp2_sw;\n                            '],{})

# Unknown::unknown(([], {}))

# CompressedROp::c_mul(['\n                            Rp1_sd = rvSext(Rp1_sd * Rp2_sd);\n                        ', 'IntMultOp'],{})

# CompressedROp::c_zext_b(['\n                                Rp1 = Rp1 & 0xFFULL;\n                            '],{})

# CompressedROp::c_sext_b(['\n                                Rp1 = sext_8(Rp1 & 0xFFULL);\n                            '],{})

# CompressedROp::c_zext_h(['\n                                Rp1 = Rp1 & 0xFFFFULL;\n                            '],{})

# CompressedROp::c_sext_h(['\n                                Rp1 = sext_16(Rp1 & 0xFFFFULL);\n                            '],{})

# CompressedROp::c_zext_w(['\n                                    Rp1 = bits(Rp1, 31, 0);\n                                '],{})

# Unknown::unknown(([], {}))

# CompressedROp::c_not(['\n                                Rp1 = ~Rp1;\n                            '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# CJOp::c_j((['\n            NPC = rvSext(PC + imm);\n        ', 'IsDirectControl', 'IsUncondControl'], {}))

# CBOp::c_beqz(['\n                if (rvSext(Rp1) == 0)\n                    NPC = rvSext(PC + imm);\n                else\n                    NPC = NPC;\n            ', 'IsDirectControl', 'IsCondControl'],{})

# CBOp::c_bnez(['\n                if (rvSext(Rp1) != 0)\n                    NPC = rvSext(PC + imm);\n                else\n                    NPC = NPC;\n            ', 'IsDirectControl', 'IsCondControl'],{})

# Unknown::unknown(([], {}))


# CompressedLoad::c_fldsp(['\n                    offset = CIMM5<4:3> << 3 |\n                             CIMM1 << 5 |\n                             CIMM5<2:0> << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Fc1_bits = Mem;\n                ', '\n                    EA = rvSext(sp + offset);\n                '],{})

# Unknown::unknown(([], {}))


# CompressedLoad::c_flwsp(['\n                    offset = CIMM5<4:2> << 2 |\n                             CIMM1 << 5 |\n                             CIMM5<1:0> << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f32(Mem_uw));\n                    Fc1_bits = fd.v;\n                ', '\n                    EA = rvSext(sp_uw + offset);\n                '],{})


# Unknown::unknown(([], {}))


# CROp::c_mv((['\n                    // RC1 == 0 is HINT\n                    Rc1 = rvSext(Rc2);\n                '], {}))


# CJump::c_jalr((['\n                        ra = rvSext(NPC);\n                        NPC = rvSext(Rc1 & (~0x1));\n                    ', 'IsIndirectControl', 'IsUncondControl', 'IsCall'], {}))

# CompressedROp::c_add((['\n                    // RC1 == 0 is HINT\n                    Rc1_sd = rvSext(Rc1_sd + Rc2_sd);\n                '], {}))

# Unknown::unknown(([], {}))

# CmJalt::cm_jt((['\n                            NPC = rvSext((base + imm) & (~0x1));\n                        ', 'IsIndirectControl', 'IsUncondControl'], {}))

# CmJalt::cm_jalt((['\n                            ra = rvSext(NPC);\n                            NPC = rvSext((base + imm) & (~0x1));\n                        ', 'IsIndirectControl', 'IsUncondControl', 'IsCall'], {}))

# CmMvsa01::cm_mvsa01(([], {}))

# CPP: Cm_mvsa01::Cm_mvsa01(ExtMachInst mach_inst)
# CPP:         : RiscvMacroInst("cm_mvsa01", mach_inst, IntAluOp)
# CPP:     {
# CPP:         StaticInstPtr cur_inst
# CPP:         cur_inst = new Cm_mvsa01MvMicroInst(
# CPP:             mach_inst, int_reg::A0, StackRegs[mach_inst.r1s])
# CPP:         microops.emplace_back(cur_inst)
# CPP:         cur_inst = new Cm_mvsa01MvMicroInst(
# CPP:             mach_inst, int_reg::A1, StackRegs[mach_inst.r2s])
# CPP:         microops.emplace_back(cur_inst)
# CPP:         microops.front()->setFirstMicroop()
# CPP:         microops.back()->setLastMicroop()
# CPP:     }

# CPP: Cm_mvsa01MvMicroInst::Cm_mvsa01MvMicroInst(
# CPP:         ExtMachInst mach_inst, RegId push_reg, RegId pop_reg)
# CPP:         : RiscvMicroInst("mv", mach_inst, IntAluOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((pop_reg) == 0) ? RegId() : intRegClass[pop_reg])
# CPP:         self._src_regs.append(((push_reg) == 0) ? RegId() : intRegClass[push_reg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     }

# CmMva01s::cm_mva01s(([], {}))

# CPP: Cm_mva01s::Cm_mva01s(ExtMachInst mach_inst)
# CPP:         : RiscvMacroInst("cm_mva01s", mach_inst, IntAluOp)
# CPP:     {
# CPP:         StaticInstPtr cur_inst
# CPP:         cur_inst = new Cm_mva01sMvMicroInst(
# CPP:             mach_inst, StackRegs[mach_inst.r1s], int_reg::A0)
# CPP:         cur_inst->setDelayedCommit()
# CPP:         microops.emplace_back(cur_inst)
# CPP:         cur_inst = new Cm_mva01sMvMicroInst(
# CPP:             mach_inst, StackRegs[mach_inst.r2s], int_reg::A1)
# CPP:         cur_inst->setDelayedCommit()
# CPP:         microops.emplace_back(cur_inst)
# CPP:         microops.front()->setFirstMicroop()
# CPP:         microops.back()->setLastMicroop()
# CPP:     }

# CPP: Cm_mva01sMvMicroInst::Cm_mva01sMvMicroInst(
# CPP:         ExtMachInst mach_inst, RegId push_reg, RegId pop_reg)
# CPP:         : RiscvMicroInst("mv", mach_inst, IntAluOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((pop_reg) == 0) ? RegId() : intRegClass[pop_reg])
# CPP:         self._src_regs.append(((push_reg) == 0) ? RegId() : intRegClass[push_reg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     }

# Unknown::unknown(([], {}))

# CmPush::cm_push(([], {}))

# CPP: Cm_push32MicroInst::Cm_push32MicroInst(
# CPP:         ExtMachInst mach_inst, RegId push_reg, int64_t offset)
# CPP:         : RiscvMicroInst("sw", mach_inst, MemWriteOp),
# CPP:         offset(offset)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 0

# CPP:         self._src_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:         self._src_regs.append(((push_reg) == 0) ? RegId() : intRegClass[push_reg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsStore"] = True
# CPP: memAccessFlags = MMU::WordAlign
# CPP:     }

# CPP: Cm_push64MicroInst::Cm_push64MicroInst(
# CPP:         ExtMachInst mach_inst, RegId push_reg, int64_t offset)
# CPP:         : RiscvMicroInst("sd", mach_inst, MemWriteOp),
# CPP:         offset(offset)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 0

# CPP:         self._src_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:         self._src_regs.append(((push_reg) == 0) ? RegId() : intRegClass[push_reg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsStore"] = True
# CPP: memAccessFlags = MMU::DoubleWordAlign
# CPP:     }

# CPP: Cm_pushSpAdjMicroInst::Cm_pushSpAdjMicroInst(ExtMachInst mach_inst, int64_t adj)
# CPP:         : RiscvMicroInst("addi", mach_inst, IntAluOp), adj(adj)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:         self._src_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     }

# CmPop::cm_pop(([], {}))

# CPP: Cm_pop32MicroInst::Cm_pop32MicroInst(
# CPP:         ExtMachInst mach_inst, RegId pop_reg, int64_t offset)
# CPP:         : RiscvMicroInst("lw", mach_inst, MemReadOp),
# CPP:         offset(offset)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((pop_reg) == 0) ? RegId() : intRegClass[pop_reg])
# CPP:         self._src_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = MMU::WordAlign
# CPP:     }

# CPP: Cm_pop64MicroInst::Cm_pop64MicroInst(
# CPP:         ExtMachInst mach_inst, RegId pop_reg, int64_t offset)
# CPP:         : RiscvMicroInst("ld", mach_inst, MemReadOp),
# CPP:         offset(offset)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((pop_reg) == 0) ? RegId() : intRegClass[pop_reg])
# CPP:         self._src_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = MMU::DoubleWordAlign
# CPP:     }

# CPP: Cm_popSpAdjMicroInst::Cm_popSpAdjMicroInst(ExtMachInst mach_inst, int64_t adj)
# CPP:         : RiscvMicroInst("addi", mach_inst, IntAluOp), adj(adj)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:         self._src_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     }

# Unknown::unknown(([], {}))

# CmPop::cm_popretz(([], {'is_ret': 'True', 'has_a0': 'True'}))

# CPP: Cm_popretz32MicroInst::Cm_popretz32MicroInst(
# CPP:         ExtMachInst mach_inst, RegId pop_reg, int64_t offset)
# CPP:         : RiscvMicroInst("lw", mach_inst, MemReadOp),
# CPP:         offset(offset)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((pop_reg) == 0) ? RegId() : intRegClass[pop_reg])
# CPP:         self._src_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = MMU::WordAlign
# CPP:     }

# CPP: Cm_popretz64MicroInst::Cm_popretz64MicroInst(
# CPP:         ExtMachInst mach_inst, RegId pop_reg, int64_t offset)
# CPP:         : RiscvMicroInst("ld", mach_inst, MemReadOp),
# CPP:         offset(offset)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((pop_reg) == 0) ? RegId() : intRegClass[pop_reg])
# CPP:         self._src_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = MMU::DoubleWordAlign
# CPP:     }

# CPP: Cm_popretzSpAdjMicroInst::Cm_popretzSpAdjMicroInst(ExtMachInst mach_inst, int64_t adj)
# CPP:         : RiscvMicroInst("addi", mach_inst, IntAluOp), adj(adj)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:         self._src_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     }

# CPP: Cm_popretzMvMicroInst::Cm_popretzMvMicroInst(
# CPP:         ExtMachInst mach_inst, RegId push_reg, RegId pop_reg)
# CPP:         : RiscvMicroInst("mv", mach_inst, IntAluOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((pop_reg) == 0) ? RegId() : intRegClass[pop_reg])
# CPP:         self._src_regs.append(((push_reg) == 0) ? RegId() : intRegClass[push_reg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     }

# CPP: Cm_popretzRetMicroInst::Cm_popretzRetMicroInst(ExtMachInst mach_inst)
# CPP:         : RiscvMicroInst("jr", mach_inst, IntAluOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 0

# CPP:         self._src_regs.append(((ReturnAddrReg) == 0) ? RegId() : intRegClass[ReturnAddrReg])
# CPP:     self.flags["IsControl"] = True
# CPP:     self.flags["IsIndirectControl"] = True
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsReturn"] = True
# CPP:     self.flags["IsUncondControl"] = True
# CPP:     }

# CmPop::cm_popret(([], {'is_ret': 'True'}))

# CPP: Cm_popret32MicroInst::Cm_popret32MicroInst(
# CPP:         ExtMachInst mach_inst, RegId pop_reg, int64_t offset)
# CPP:         : RiscvMicroInst("lw", mach_inst, MemReadOp),
# CPP:         offset(offset)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((pop_reg) == 0) ? RegId() : intRegClass[pop_reg])
# CPP:         self._src_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = MMU::WordAlign
# CPP:     }

# CPP: Cm_popret64MicroInst::Cm_popret64MicroInst(
# CPP:         ExtMachInst mach_inst, RegId pop_reg, int64_t offset)
# CPP:         : RiscvMicroInst("ld", mach_inst, MemReadOp),
# CPP:         offset(offset)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((pop_reg) == 0) ? RegId() : intRegClass[pop_reg])
# CPP:         self._src_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = MMU::DoubleWordAlign
# CPP:     }

# CPP: Cm_popretSpAdjMicroInst::Cm_popretSpAdjMicroInst(ExtMachInst mach_inst, int64_t adj)
# CPP:         : RiscvMicroInst("addi", mach_inst, IntAluOp), adj(adj)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:         self._src_regs.append(((StackPointerReg) == 0) ? RegId() : intRegClass[StackPointerReg])
# CPP:     self.flags["IsInteger"] = True
# CPP:     }

# CPP: Cm_popretRetMicroInst::Cm_popretRetMicroInst(ExtMachInst mach_inst)
# CPP:         : RiscvMicroInst("jr", mach_inst, IntAluOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 0

# CPP:         self._src_regs.append(((ReturnAddrReg) == 0) ? RegId() : intRegClass[ReturnAddrReg])
# CPP:     self.flags["IsControl"] = True
# CPP:     self.flags["IsIndirectControl"] = True
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsReturn"] = True
# CPP:     self.flags["IsUncondControl"] = True
# CPP:     }

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# CompressedStore::c_fsdsp(['\n                    offset = CIMM6<5:3> << 3 |\n                             CIMM6<2:0> << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Mem_ud = Fc2_bits;\n                ', '\n                    EA = rvSext(sp + offset);\n                '],{})

# Unknown::unknown(([], {}))

# CompressedStore::c_swsp(['\n                offset = CIMM6<5:2> << 2 |\n                         CIMM6<1:0> << 6;\n            ', '\n                Mem_uw = Rc2_uw;\n            ', '\n                EA = rvSext(sp + offset);\n            '],{})

# CompressedStore::c_fswsp(['\n                    offset = CIMM6<5:2> << 2 |\n                             CIMM6<1:0> << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uw = unboxF32(boxF32(Fc2_bits));\n                ', '\n                    EA = rvSext(sp_uw + offset);\n                '],{})

# CompressedStore::c_sdsp(['\n                    offset = CIMM6<5:3> << 3 |\n                             CIMM6<2:0> << 6;\n                ', '\n                    Mem = Rc2;\n                ', '\n                    EA = sp + offset;\n                '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Load::lb(['\n                    Rd_sd = Mem_sb;\n                '],{})

# Load::lh(['\n                    Rd_sd = Mem_sh;\n                '],{})

# Load::lw(['\n                    Rd_sd = Mem_sw;\n                '],{})

# Load::ld(['\n                        Rd_sd = Mem_sd;\n                    '],{})

# Unknown::unknown(([], {}))

# Load::lbu(['\n                    Rd = Mem_ub;\n                '],{})

# Load::lhu(['\n                    Rd = Mem_uh;\n                '],{})

# Load::lwu(['\n                        Rd = Mem_uw;\n                    '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Load::flh(['\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f16(Mem_uh));\n                    Fd_bits = fd.v;\n                '],{'inst_flags': 'FloatMemReadOp'})

# Load::flw(['\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f32(Mem_uw));\n                    Fd_bits = fd.v;\n                '],{'inst_flags': 'FloatMemReadOp'})

# Load::fld(['\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f64(Mem));\n                    Fd_bits = fd.v;\n                '],{'inst_flags': 'FloatMemReadOp'})

# VleOp::vle8_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))


# VlSegOp::vlseg2e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg3e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg4e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg5e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg6e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg7e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg8e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlWholeOp::vl1re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl2re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl4re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl8re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# Unknown::unknown(([], {}))

# VlmOp::vlm_v((['\n                        Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                    '], {'inst_flags': 'SimdUnitStrideMaskLoadOp'}))


# VleOp::vle8ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))


# VlSegOp::vlseg2e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg3e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg4e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg5e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg6e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg7e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg8e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VlIndexOp::vluxei8_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# VlStrideOp::vlse8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})


# VlStrideOp::vlsseg2e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg3e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg4e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg5e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg6e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg7e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg8e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlIndexOp::vloxei8_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# Unknown::unknown(([], {}))

# VleOp::vle16_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))


# VlSegOp::vlseg2e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg3e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg4e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg5e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg6e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg7e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg8e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlWholeOp::vl1re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl2re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl4re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl8re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# Unknown::unknown(([], {}))

# VleOp::vle16ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))


# VlSegOp::vlseg2e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg3e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg4e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg5e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg6e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg7e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg8e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VlIndexOp::vluxei16_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# VlStrideOp::vlse16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})


# VlStrideOp::vlsseg2e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg3e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg4e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg5e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg6e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg7e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg8e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlIndexOp::vloxei16_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# Unknown::unknown(([], {}))

# VleOp::vle32_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))


# VlSegOp::vlseg2e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg3e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg4e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg5e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg6e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg7e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg8e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlWholeOp::vl1re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl2re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl4re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl8re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# Unknown::unknown(([], {}))

# VleOp::vle32ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))


# VlSegOp::vlseg2e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg3e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg4e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg5e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg6e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg7e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg8e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VlIndexOp::vluxei32_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# VlStrideOp::vlse32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})


# VlStrideOp::vlsseg2e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg3e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg4e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg5e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg6e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg7e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg8e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlIndexOp::vloxei32_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# Unknown::unknown(([], {}))

# VleOp::vle64_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))


# VlSegOp::vlseg2e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg3e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg4e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg5e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg6e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg7e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# VlSegOp::vlseg8e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlWholeOp::vl1re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl2re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl4re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# VlWholeOp::vl8re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


# Unknown::unknown(([], {}))

# VleOp::vle64ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))


# VlSegOp::vlseg2e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg3e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg4e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg5e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg6e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg7e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# VlSegOp::vlseg8e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VlIndexOp::vluxei64_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# VlStrideOp::vlse64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})


# VlStrideOp::vlsseg2e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg3e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg4e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg5e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg6e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg7e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# VlStrideOp::vlsseg8e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


# Unknown::unknown(([], {}))

# VlIndexOp::vloxei64_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FenceOp::fence(['\n                ', 'uint64_t', 'IsReadBarrier', 'IsWriteBarrier', 'No_OpClass'],{})

# FenceOp::fence_i(['\n                ', 'uint64_t', 'IsNonSpeculative', 'IsSerializeAfter', 'IsSquashAfter', 'No_OpClass'],{})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# IOp::zip(['\n                            Rd_sw = _rvk_emu_zip_32(Rs1_sw);\n                        '],{'imm_code': ' imm = SHAMT5; '})

# Unknown::unknown(([], {}))

# IOp::sha256sum0(['\n                            Rd_sw = _rvk_emu_sha256sum0(Rs1_sw);\n                        '],{})

# IOp::sha256sum1(['\n                            Rd_sw = _rvk_emu_sha256sum1(Rs1_sw);\n                        '],{})

# IOp::sha256sig0(['\n                            Rd_sw = _rvk_emu_sha256sig0(Rs1_sw);\n                        '],{})

# IOp::sha256sig1(['\n                            Rd_sw = _rvk_emu_sha256sig1(Rs1_sw);\n                        '],{})

# IOp::sha512sum0(['\n                                Rd_sd = _rvk_emu_sha512sum0(Rs1_sd);\n                            '],{})

# Unknown::unknown(([], {}))

# IOp::sha512sum1(['\n                                Rd_sd = _rvk_emu_sha512sum1(Rs1_sd);\n                            '],{})

# Unknown::unknown(([], {}))

# IOp::sha512sig0(['\n                                Rd_sd = _rvk_emu_sha512sig0(Rs1_sd);\n                            '],{})

# Unknown::unknown(([], {}))

# IOp::sha512sig1(['\n                                Rd_sd = _rvk_emu_sha512sig1(Rs1_sd);\n                            '],{})

# Unknown::unknown(([], {}))

# IOp::sm3p0(['\n                            Rd_sw = _rvk_emu_sm3p0(Rs1_sw);\n                        '],{})

# IOp::sm3p1(['\n                            Rd_sw = _rvk_emu_sm3p1(Rs1_sw);\n                        '],{})

# Unknown::unknown(([], {}))


# IOp::aes64im(['\n                                Rd_sd = _rvk_emu_aes64im(Rs1_sd);\n                            '],{})

# Unknown::unknown(([], {}))

# IOp::aes64ks1i(['\n                                Rd_sd = _rvk_emu_aes64ks1i(Rs1_sd, imm);\n                            '],{'imm_type': 'int32_t', 'imm_code': ' imm = RNUM; '})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# ROp::clz(['\n                            Rd = (mach_inst.rv_type == RV32)\n                                ? clz32(Rs1) : clz64(Rs1);\n                        '],{})

# ROp::ctz(['\n                            Rd = (mach_inst.rv_type == RV32)\n                                ? ctz32(Rs1) : ctz64(Rs1);\n                        '],{})

# ROp::cpop(['\n                            Rd = (mach_inst.rv_type == RV32)\n                                ? popCount(Rs1<31:0>) : popCount(Rs1);\n                        '],{})

# ROp::sext_b(['\n                            Rd = sext_8(Rs1_ub);\n                        '],{})

# ROp::sext_h(['\n                            Rd = sext_16(Rs1_uh);\n                        '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# IOp::addi(['\n                    Rd_sd = rvSext(Rs1_sd + imm);\n                '],{})

# IOp::slti(['\n                    Rd = (rvSext(Rs1_sd) < imm) ? 1 : 0;\n                '],{})

# IOp::sltiu(['\n                    Rd = (rvZext(Rs1) < imm) ? 1 : 0;\n                ', 'uint64_t'],{'imm_code': ' imm = rvZext(sext_12(IMM12)); '})

# IOp::xori(['\n                    Rd = rvSext(Rs1 ^ imm);\n                ', 'uint64_t'],{})


# IOp::unzip(['\n                            Rd_sw = _rvk_emu_unzip_32(Rs1_sw);\n                        '],{'imm_code': ' imm = SHAMT5; '})

# Unknown::unknown(([], {}))

# IOp::orc_b(['\n                        uint64_t result = 0;\n                        result |= (Rs1<7:0> ? UINT64_C(0xff) : 0x0);\n                        result |= (Rs1<15:8> ? UINT64_C(0xff) : 0x0) << 8;\n                        result |= (Rs1<23:16> ? UINT64_C(0xff) : 0x0) << 16;\n                        result |= (Rs1<31:24> ? UINT64_C(0xff) : 0x0) << 24;\n                        result |= (Rs1<39:32> ? UINT64_C(0xff) : 0x0) << 32;\n                        result |= (Rs1<47:40> ? UINT64_C(0xff) : 0x0) << 40;\n                        result |= (Rs1<55:48> ? UINT64_C(0xff) : 0x0) << 48;\n                        result |= (Rs1<63:56> ? UINT64_C(0xff) : 0x0) << 56;\n                        Rd = rvSext(result);\n                    '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})


# ROp::brev8((['\n                            if (mach_inst.rv_type == RV32) {\n                                Rd_sd = _rvk_emu_brev8_32(Rs1_sd);\n                            } else {\n                                Rd_sd = _rvk_emu_brev8_64(Rs1_sd);\n                            }\n                        '], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Load::prefetch_i((['\n                                uint64_t temp = Mem_ub; temp = temp;\n                            '], {'offset_code': '\n                                offset = IMM7 << 5;\n                            ', 'mem_flags': ['PREFETCH'], 'inst_flags': 'IsInstPrefetch'}))

# Load::prefetch_r((['\n                                uint64_t temp = Mem_ub; temp = temp;\n                            '], {'offset_code': '\n                                offset = IMM7 << 5;\n                            ', 'mem_flags': ['PREFETCH'], 'inst_flags': 'IsDataPrefetch'}))

# Load::prefetch_w((['\n                                uint64_t temp = Mem_ub; temp = temp;\n                            '], {'offset_code': '\n                                offset = IMM7 << 5;\n                            ', 'mem_flags': ['PF_EXCLUSIVE'], 'inst_flags': 'IsDataPrefetch'}))

# IOp::ori_hint(['\n                            Rd = rvSext(Rs1 | imm);\n                        ', 'uint64_t'],{})

# IOp::ori(['\n                        Rd = rvSext(Rs1 | imm);\n                    ', 'uint64_t'],{})

# IOp::andi(['\n                    Rd = rvSext(Rs1 & imm);\n                ', 'uint64_t'],{})

# Unknown::unknown(([], {}))

# UOp::auipc((['\n            Rd = rvSext(PC + (sext_20(imm) << 12));\n        '], {}))

# IOp::addiw(['\n                        Rd_sw = (int32_t)(Rs1_sw + imm);\n                    ', 'int32_t'],{})

# IOp::slliw(['\n                            Rd_sd = Rs1_sw << imm;\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})

# IOp::slli_uw(['\n                            Rd = ((uint64_t)(Rs1_uw)) << imm;\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})

# IOp::clzw(['\n                                Rd = clz32(Rs1);\n                            '],{})

# IOp::ctzw(['\n                                Rd = ctz32(Rs1);\n                            '],{})

# IOp::cpopw(['\n                                Rd = popCount(Rs1<31:0>);\n                            '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# IOp::srliw(['\n                            Rd_sd = (int32_t)(Rs1_uw >> imm);\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})

# IOp::sraiw(['\n                            Rd_sd = Rs1_sw >> imm;\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})

# IOp::roriw(['\n                            Rd = (int32_t) ((Rs1_uw >> imm)\n                                | (Rs1_uw << ((32 - imm) & (32 - 1))));\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Store::sb(['\n                    Mem_ub = Rs2_ub;\n                '],{})

# Store::sh(['\n                    Mem_uh = Rs2_uh;\n                '],{})

# Store::sw(['\n                    Mem_uw = Rs2_uw;\n                '],{})

# Store::sd(['\n                        Mem_ud = Rs2_ud;\n                    '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Store::fsh(['\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uh = unboxF16(boxF16(Fs2_bits));\n                '],{'inst_flags': 'FloatMemWriteOp'})

# Store::fsw(['\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uw = unboxF32(boxF32(Fs2_bits));\n                '],{'inst_flags': 'FloatMemWriteOp'})

# Store::fsd(['\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_ud = Fs2_bits;\n                '],{'inst_flags': 'FloatMemWriteOp'})

# VseOp::vse8_v((['\n                            Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))


# VsSegOp::vsseg2e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg3e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg4e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg5e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg6e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg7e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg8e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# Unknown::unknown(([], {}))

# VsWholeOp::vs1r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})


# VsWholeOp::vs2r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})


# VsWholeOp::vs4r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})


# VsWholeOp::vs8r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})


# Unknown::unknown(([], {}))

# VsmOp::vsm_v((['\n                        Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                    '], {'inst_flags': 'SimdUnitStrideMaskStoreOp'}))


# Unknown::unknown(([], {}))

# VsIndexOp::vsuxei8_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# VsStrideOp::vsse8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg2e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg3e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg4e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg5e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg6e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg7e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg8e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# Unknown::unknown(([], {}))

# VsIndexOp::vsoxei8_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# Unknown::unknown(([], {}))

# VseOp::vse16_v((['\n                            Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))


# VsSegOp::vsseg2e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg3e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg4e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg5e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg6e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg7e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg8e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VsIndexOp::vsuxei16_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# VsStrideOp::vsse16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg2e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg3e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg4e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg5e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg6e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg7e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg8e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# Unknown::unknown(([], {}))

# VsIndexOp::vsoxei16_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# Unknown::unknown(([], {}))

# VseOp::vse32_v((['\n                            Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))


# VsSegOp::vsseg2e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg3e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg4e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg5e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg6e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg7e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg8e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VsIndexOp::vsuxei32_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# VsStrideOp::vsse32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg2e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg3e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg4e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg5e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg6e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg7e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg8e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# Unknown::unknown(([], {}))

# VsIndexOp::vsoxei32_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# Unknown::unknown(([], {}))

# VseOp::vse64_v((['\n                            Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))


# VsSegOp::vsseg2e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg3e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg4e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg5e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg6e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg7e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# VsSegOp::vsseg8e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VsIndexOp::vsuxei64_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# VsStrideOp::vsse64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg2e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg3e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg4e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg5e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg6e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg7e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# VsStrideOp::vssseg8e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


# Unknown::unknown(([], {}))

# VsIndexOp::vsoxei64_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# LoadReserved::lr_w((['\n                    Rd_sd = Mem_sw;\n                '], {'mem_flags': ['LLSC', 'ARCH_BITS & XlateFlags::LR']}))

# CPP: Lr_w::Lr_w(ExtMachInst mach_inst):
# CPP:         LoadReserved("lr_w", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr lrsc
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         lrsc = new Lr_wMicro(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             lrsc->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             lrsc->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             lrsc->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, lrsc, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, lrsc}
# CPP:         } else if (AQ) {
# CPP:             microops = {lrsc, acq_fence}
# CPP:         } else {
# CPP:             microops = {lrsc}
# CPP:         }
# CPP:     }

# CPP: Lr_w::Lr_wMicro::Lr_wMicro(
# CPP:         ExtMachInst mach_inst, Lr_w *_p)
# CPP:             : LoadReservedMicro("lr_w", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::LLSC)|(Request::ARCH_BITS & XlateFlags::LR)|MMU::WordAlign
# CPP:     }

# StoreCond::sc_w((['\n                    Mem_uw = Rs2_uw;\n                ', '\n                    Rd = rvSext(result);\n                '], {'inst_flags': 'IsStoreConditional', 'mem_flags': 'LLSC'}))

# CPP: Sc_w::Sc_w(ExtMachInst mach_inst):
# CPP:         StoreCond("sc_w", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr lrsc
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         lrsc = new Sc_wMicro(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             lrsc->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             lrsc->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             lrsc->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, lrsc, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, lrsc}
# CPP:         } else if (AQ) {
# CPP:             microops = {lrsc, acq_fence}
# CPP:         } else {
# CPP:             microops = {lrsc}
# CPP:         }
# CPP:     }

# CPP: Sc_w::Sc_wMicro::Sc_wMicro(
# CPP:         ExtMachInst mach_inst, Sc_w *_p)
# CPP:             : StoreCondMicro("sc_w", mach_inst, MemWriteOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsStore"] = True
# CPP:     self.flags["IsStoreConditional"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::LLSC)|MMU::WordAlign
# CPP:     }

# AtomicMemOp::amoadd_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_int32_t *amo_op =\n                          new AtomicGenericOp_int32_t(Rs2_sw,\n                                  [](int32_t* b, int32_t a){\n                                      int32_t mem_data = letoh(*b);\n                                      int32_t new_data = mem_data + a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amoadd_w::Amoadd_w(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amoadd_w", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amoadd_wRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amoadd_w::Amoadd_wRMW::Amoadd_wRMW(
# CPP:         ExtMachInst mach_inst, Amoadd_w *_p)
# CPP:             : AtomicMemOpMicro("amoadd_w[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::WordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amoswap_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){ *b = a; });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amoswap_w::Amoswap_w(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amoswap_w", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amoswap_wRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amoswap_w::Amoswap_wRMW::Amoswap_wRMW(
# CPP:         ExtMachInst mach_inst, Amoswap_w *_p)
# CPP:             : AtomicMemOpMicro("amoswap_w[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::WordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amoxor_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){\n                                      uint32_t mem_data = letoh(*b);\n                                      uint32_t new_data = mem_data ^ a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amoxor_w::Amoxor_w(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amoxor_w", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amoxor_wRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amoxor_w::Amoxor_wRMW::Amoxor_wRMW(
# CPP:         ExtMachInst mach_inst, Amoxor_w *_p)
# CPP:             : AtomicMemOpMicro("amoxor_w[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::WordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amoor_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){\n                                      uint32_t mem_data = letoh(*b);\n                                      uint32_t new_data = mem_data | a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amoor_w::Amoor_w(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amoor_w", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amoor_wRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amoor_w::Amoor_wRMW::Amoor_wRMW(
# CPP:         ExtMachInst mach_inst, Amoor_w *_p)
# CPP:             : AtomicMemOpMicro("amoor_w[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::WordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amoand_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){\n                                      uint32_t mem_data = letoh(*b);\n                                      uint32_t new_data = mem_data & a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amoand_w::Amoand_w(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amoand_w", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amoand_wRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amoand_w::Amoand_wRMW::Amoand_wRMW(
# CPP:         ExtMachInst mach_inst, Amoand_w *_p)
# CPP:             : AtomicMemOpMicro("amoand_w[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::WordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amomin_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_int32_t *amo_op =\n                      new AtomicGenericOp_int32_t(Rs2_sw,\n                        [](int32_t* b, int32_t a){\n                            int32_t mem_data = letoh(*b);\n                            int32_t new_data = (a < mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amomin_w::Amomin_w(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amomin_w", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amomin_wRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amomin_w::Amomin_wRMW::Amomin_wRMW(
# CPP:         ExtMachInst mach_inst, Amomin_w *_p)
# CPP:             : AtomicMemOpMicro("amomin_w[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::WordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amomax_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_int32_t *amo_op =\n                      new AtomicGenericOp_int32_t(Rs2_sw,\n                        [](int32_t* b, int32_t a){\n                            int32_t mem_data = letoh(*b);\n                            int32_t new_data = (a > mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amomax_w::Amomax_w(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amomax_w", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amomax_wRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amomax_w::Amomax_wRMW::Amomax_wRMW(
# CPP:         ExtMachInst mach_inst, Amomax_w *_p)
# CPP:             : AtomicMemOpMicro("amomax_w[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::WordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amominu_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                      new AtomicGenericOp_uint32_t(Rs2_uw,\n                        [](uint32_t* b, uint32_t a){\n                            uint32_t mem_data = letoh(*b);\n                            uint32_t new_data = (a < mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amominu_w::Amominu_w(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amominu_w", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amominu_wRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amominu_w::Amominu_wRMW::Amominu_wRMW(
# CPP:         ExtMachInst mach_inst, Amominu_w *_p)
# CPP:             : AtomicMemOpMicro("amominu_w[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::WordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amomaxu_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                      new AtomicGenericOp_uint32_t(Rs2_uw,\n                        [](uint32_t* b, uint32_t a){\n                            uint32_t mem_data = letoh(*b);\n                            uint32_t new_data = (a > mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amomaxu_w::Amomaxu_w(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amomaxu_w", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amomaxu_wRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amomaxu_w::Amomaxu_wRMW::Amomaxu_wRMW(
# CPP:         ExtMachInst mach_inst, Amomaxu_w *_p)
# CPP:             : AtomicMemOpMicro("amomaxu_w[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::WordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# Unknown::unknown(([], {}))

# LoadReserved::lr_d((['\n                        Rd_sd = Mem_sd;\n                    '], {'mem_flags': ['LLSC', 'ARCH_BITS & XlateFlags::LR']}))

# CPP: Lr_d::Lr_d(ExtMachInst mach_inst):
# CPP:         LoadReserved("lr_d", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr lrsc
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         lrsc = new Lr_dMicro(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             lrsc->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             lrsc->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             lrsc->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, lrsc, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, lrsc}
# CPP:         } else if (AQ) {
# CPP:             microops = {lrsc, acq_fence}
# CPP:         } else {
# CPP:             microops = {lrsc}
# CPP:         }
# CPP:     }

# CPP: Lr_d::Lr_dMicro::Lr_dMicro(
# CPP:         ExtMachInst mach_inst, Lr_d *_p)
# CPP:             : LoadReservedMicro("lr_d", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::LLSC)|(Request::ARCH_BITS & XlateFlags::LR)|MMU::DoubleWordAlign
# CPP:     }

# StoreCond::sc_d((['\n                        Mem = Rs2;\n                    ', '\n                        Rd = result;\n                    '], {'mem_flags': 'LLSC', 'inst_flags': 'IsStoreConditional'}))

# CPP: Sc_d::Sc_d(ExtMachInst mach_inst):
# CPP:         StoreCond("sc_d", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr lrsc
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         lrsc = new Sc_dMicro(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             lrsc->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             lrsc->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             lrsc->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, lrsc, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, lrsc}
# CPP:         } else if (AQ) {
# CPP:             microops = {lrsc, acq_fence}
# CPP:         } else {
# CPP:             microops = {lrsc}
# CPP:         }
# CPP:     }

# CPP: Sc_d::Sc_dMicro::Sc_dMicro(
# CPP:         ExtMachInst mach_inst, Sc_d *_p)
# CPP:             : StoreCondMicro("sc_d", mach_inst, MemWriteOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsStore"] = True
# CPP:     self.flags["IsStoreConditional"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::LLSC)|MMU::DoubleWordAlign
# CPP:     }

# AtomicMemOp::amoadd_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_int64_t *amo_op =\n                              new AtomicGenericOp_int64_t(Rs2_sd,\n                                      [](int64_t* b, int64_t a){\n                                          int64_t mem_data = letoh(*b);\n                                          int64_t new_data = mem_data + a;\n                                          *b = htole(new_data);\n                                      });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amoadd_d::Amoadd_d(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amoadd_d", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amoadd_dRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amoadd_d::Amoadd_dRMW::Amoadd_dRMW(
# CPP:         ExtMachInst mach_inst, Amoadd_d *_p)
# CPP:             : AtomicMemOpMicro("amoadd_d[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::DoubleWordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amoswap_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                      [](uint64_t* b, uint64_t a){ *b = a; });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amoswap_d::Amoswap_d(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amoswap_d", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amoswap_dRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amoswap_d::Amoswap_dRMW::Amoswap_dRMW(
# CPP:         ExtMachInst mach_inst, Amoswap_d *_p)
# CPP:             : AtomicMemOpMicro("amoswap_d[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::DoubleWordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amoxor_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                     [](uint64_t* b, uint64_t a){\n                                         uint64_t mem_data = letoh(*b);\n                                         uint64_t new_data = mem_data ^ a;\n                                         *b = htole(new_data);\n                                     });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amoxor_d::Amoxor_d(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amoxor_d", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amoxor_dRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amoxor_d::Amoxor_dRMW::Amoxor_dRMW(
# CPP:         ExtMachInst mach_inst, Amoxor_d *_p)
# CPP:             : AtomicMemOpMicro("amoxor_d[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::DoubleWordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amoor_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                     [](uint64_t* b, uint64_t a){\n                                         uint64_t mem_data = letoh(*b);\n                                         uint64_t new_data = mem_data | a;\n                                         *b = htole(new_data);\n                                     });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amoor_d::Amoor_d(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amoor_d", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amoor_dRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amoor_d::Amoor_dRMW::Amoor_dRMW(
# CPP:         ExtMachInst mach_inst, Amoor_d *_p)
# CPP:             : AtomicMemOpMicro("amoor_d[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::DoubleWordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amoand_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                     [](uint64_t* b, uint64_t a){\n                                         uint64_t mem_data = letoh(*b);\n                                         uint64_t new_data = mem_data & a;\n                                         *b = htole(new_data);\n                                     });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amoand_d::Amoand_d(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amoand_d", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amoand_dRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amoand_d::Amoand_dRMW::Amoand_dRMW(
# CPP:         ExtMachInst mach_inst, Amoand_d *_p)
# CPP:             : AtomicMemOpMicro("amoand_d[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::DoubleWordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amomin_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_int64_t *amo_op =\n                          new AtomicGenericOp_int64_t(Rs2_sd,\n                            [](int64_t* b, int64_t a){\n                                int64_t mem_data = letoh(*b);\n                                int64_t new_data = (a < mem_data) ?\n                                                    a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amomin_d::Amomin_d(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amomin_d", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amomin_dRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amomin_d::Amomin_dRMW::Amomin_dRMW(
# CPP:         ExtMachInst mach_inst, Amomin_d *_p)
# CPP:             : AtomicMemOpMicro("amomin_d[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::DoubleWordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amomax_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_int64_t *amo_op =\n                          new AtomicGenericOp_int64_t(Rs2_sd,\n                            [](int64_t* b, int64_t a){\n                                int64_t mem_data = letoh(*b);\n                                int64_t new_data = (a > mem_data) ?\n                                                    a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amomax_d::Amomax_d(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amomax_d", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amomax_dRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amomax_d::Amomax_dRMW::Amomax_dRMW(
# CPP:         ExtMachInst mach_inst, Amomax_d *_p)
# CPP:             : AtomicMemOpMicro("amomax_d[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::DoubleWordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amominu_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                          new AtomicGenericOp_uint64_t(Rs2_ud,\n                            [](uint64_t* b, uint64_t a){\n                                uint64_t mem_data = letoh(*b);\n                                uint64_t new_data = (a < mem_data) ?\n                                                     a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amominu_d::Amominu_d(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amominu_d", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amominu_dRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amominu_d::Amominu_dRMW::Amominu_dRMW(
# CPP:         ExtMachInst mach_inst, Amominu_d *_p)
# CPP:             : AtomicMemOpMicro("amominu_d[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::DoubleWordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# AtomicMemOp::amomaxu_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                          new AtomicGenericOp_uint64_t(Rs2_ud,\n                            [](uint64_t* b, uint64_t a){\n                                uint64_t mem_data = letoh(*b);\n                                uint64_t new_data = (a > mem_data) ?\n                                                     a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))

# CPP: Amomaxu_d::Amomaxu_d(ExtMachInst mach_inst)
# CPP:             : AtomicMemOp("amomaxu_d", mach_inst, IntAluOp)
# CPP:     {

# CPP:         StaticInstPtr rel_fence
# CPP:         StaticInstPtr rmw_op
# CPP:         StaticInstPtr acq_fence
# CPP:         // set up release fence
# CPP:         if (RL) {
# CPP:             rel_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             rel_fence->setFlag(IsFirstMicroop)
# CPP:             rel_fence->setFlag(IsReadBarrier)
# CPP:             rel_fence->setFlag(IsWriteBarrier)
# CPP:             rel_fence->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up atomic rmw op
# CPP:         rmw_op = new Amomaxu_dRMW(mach_inst, this)
# CPP:         if (!RL) {
# CPP:             rmw_op->setFlag(IsFirstMicroop)
# CPP:         }

# CPP:         if (!AQ) {
# CPP:             rmw_op->setFlag(IsLastMicroop)
# CPP:         } else {
# CPP:             rmw_op->setFlag(IsDelayedCommit)
# CPP:         }

# CPP:         // set up acquire fence
# CPP:         if (AQ) {
# CPP:             acq_fence = new MemFenceMicro(mach_inst, No_OpClass)
# CPP:             acq_fence->setFlag(IsLastMicroop)
# CPP:             acq_fence->setFlag(IsReadBarrier)
# CPP:             acq_fence->setFlag(IsWriteBarrier)
# CPP:         }

# CPP:         if (RL && AQ) {
# CPP:             microops = {rel_fence, rmw_op, acq_fence}
# CPP:         } else if (RL) {
# CPP:             microops = {rel_fence, rmw_op}
# CPP:         } else if (AQ) {
# CPP:             microops = {rmw_op, acq_fence}
# CPP:         } else {
# CPP:             microops = {rmw_op}
# CPP:         }
# CPP:     }

# CPP: Amomaxu_d::Amomaxu_dRMW::Amomaxu_dRMW(
# CPP:         ExtMachInst mach_inst, Amomaxu_d *_p)
# CPP:             : AtomicMemOpMicro("amomaxu_d[l]", mach_inst, MemReadOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsLoad"] = True
# CPP: memAccessFlags = memAccessFlags | (Request::ATOMIC_RETURN_OP)|MMU::DoubleWordAlign
# CPP:         // overwrite default flags
# CPP:         flags[IsLoad] = false
# CPP:         flags[IsStore] = false
# CPP:         flags[IsAtomic] = true
# CPP:     }

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::add(['\n                            Rd = rvSext(Rs1_sd + Rs2_sd);\n                        '],{})

# ROp::sub(['\n                            Rd = rvSext(Rs1_sd - Rs2_sd);\n                        '],{})

# Unknown::unknown(([], {}))

# ROp::mul(['\n                            Rd = rvSext(Rs1_sd * Rs2_sd);\n                        ', 'IntMultOp'],{})

# Unknown::unknown(([], {}))

# ROp::sha512sum0r(['\n                                Rd_sw = _rvk_emu_sha512sum0r(Rs1_sw, Rs2_sw);\n                            '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::sha512sum1r(['\n                                Rd_sw = _rvk_emu_sha512sum1r(Rs1_sw, Rs2_sw);\n                            '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::sha512sig0l(['\n                                Rd_sw = _rvk_emu_sha512sig0l(Rs1_sw, Rs2_sw);\n                            '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::sha512sig1l(['\n                                Rd_sw = _rvk_emu_sha512sig1l(Rs1_sw, Rs2_sw);\n                            '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::sha512sig0h(['\n                                Rd_sw = _rvk_emu_sha512sig0h(Rs1_sw, Rs2_sw);\n                            '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::sha512sig1h(['\n                                Rd_sw = _rvk_emu_sha512sig1h(Rs1_sw, Rs2_sw);\n                            '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# BSOp::aes32esi((['\n                            Rd_sw = _rvk_emu_aes32esi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))

# Unknown::unknown(([], {}))

# BSOp::aes32esmi((['\n                            Rd_sw = _rvk_emu_aes32esmi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))

# Unknown::unknown(([], {}))

# BSOp::aes32dsi((['\n                            Rd_sw = _rvk_emu_aes32dsi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))

# Unknown::unknown(([], {}))

# BSOp::aes32dsmi((['\n                            Rd_sw = _rvk_emu_aes32dsmi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))

# Unknown::unknown(([], {}))

# BSOp::sm4ed((['\n                        Rd_sw = _rvk_emu_sm4ed(Rs1_sw, Rs2_sw, bs);\n                    '], {}))

# ROp::aes64es(['\n                                Rd_sd = _rvk_emu_aes64es(Rs1_sd, Rs2_sd);\n                            '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# BSOp::sm4ks((['\n                        Rd_sw = _rvk_emu_sm4ks(Rs1_sw, Rs2_sw, bs);\n                    '], {}))

# ROp::aes64esm(['\n                                Rd_sd = _rvk_emu_aes64esm(Rs1_sd, Rs2_sd);\n                            '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::aes64ds(['\n                                Rd_sd = _rvk_emu_aes64ds(Rs1_sd, Rs2_sd);\n                            '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::aes64dsm(['\n                                Rd_sd = _rvk_emu_aes64dsm(Rs1_sd, Rs2_sd);\n                            '],{})

# Unknown::unknown(([], {}))

# ROp::aes64ks2(['\n                                Rd_sd = _rvk_emu_aes64ks2(Rs1_sd, Rs2_sd);\n                            '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::sll(['\n                        Rd = rvSext(Rs1 << rvSelect(Rs2<4:0>, Rs2<5:0>));\n                    '],{})

# ROp::mulh(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = mulh_int32_t(Rs1_sd, Rs2_sd);\n                        } else {\n                            Rd_sd = mulh_int64_t(Rs1_sd, Rs2_sd);\n                        }\n                    ', 'IntMultOp'],{})

# ROp::clmul(['\n                        uint64_t result = 0;\n                        for (int i = 0; i < rvSelect(32, 64); i++) {\n                            if ((Rs2 >> i) & 1) {\n                                result ^= Rs1 << i;\n                            }\n                        }\n                        Rd = rvSext(result);\n                    '],{})

# ROp::bset(['\n                        Rs2 &= rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 | (UINT64_C(1) << Rs2));\n                    '],{})

# ROp::bclr(['\n                        Rs2 &= rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 & (~(UINT64_C(1) << Rs2)));\n                    '],{})

# ROp::rol(['\n                        uint64_t xlen = rvSelect(32, 64);\n                        int shamt = Rs2 & (xlen - 1);\n                        Rd = rvSext((Rs1 << shamt)\n                            | (rvZext(Rs1) >> ((xlen - shamt) & (xlen - 1))));\n                    '],{})

# ROp::binv(['\n                        Rs2 &= rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 ^ (UINT64_C(1) << Rs2));\n                    '],{})

# Unknown::unknown(([], {}))

# ROp::slt(['\n                        Rd = (rvSext(Rs1_sd) < rvSext(Rs2_sd)) ? 1 : 0;\n                    '],{})

# ROp::mulhsu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = mulhsu_int32_t(Rs1_sd, Rs2);\n                        } else {\n                            Rd_sd = mulhsu_int64_t(Rs1_sd, Rs2);\n                        }\n                    ', 'IntMultOp'],{})

# ROp::clmulr(['\n                        uint64_t result = 0;\n                        uint64_t xlen = rvSelect(32, 64);\n                        uint64_t zextRs1 = rvZext(Rs1);\n                        for (int i = 0; i < xlen; i++) {\n                            if ((Rs2 >> i) & 1) {\n                                result ^= zextRs1 >> (xlen-i-1);\n                            }\n                        }\n                        Rd = rvSext(result);\n                    '],{})

# ROp::sh1add(['\n                        Rd = rvSext((Rs1 << 1) + Rs2);\n                    '],{})

# ROp::xperm4(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = _rvk_emu_xperm4_32(Rs1_sd, Rs2_sd);\n                        } else {\n                            Rd_sd = _rvk_emu_xperm4_64(Rs1_sd, Rs2_sd);\n                        }\n                    '],{})

# Unknown::unknown(([], {}))

# ROp::sltu(['\n                        Rd = (rvZext(Rs1) < rvZext(Rs2)) ? 1 : 0;\n                    '],{})

# ROp::mulhu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd = (int32_t)mulhu_uint32_t(Rs1, Rs2);\n                        } else {\n                            Rd = mulhu_uint64_t(Rs1, Rs2);\n                        }\n                    ', 'IntMultOp'],{})

# ROp::clmulh(['\n                        uint64_t result = 0;\n                        uint64_t xlen = rvSelect(32, 64);\n                        uint64_t zextRs1 = rvZext(Rs1);\n                        for (int i = 1; i < xlen; i++) {\n                            if ((Rs2 >> i) & 1) {\n                                result ^= zextRs1 >> (xlen-i);\n                            }\n                        }\n                        // The MSB can never be 1, no need to sign extend.\n                        Rd = result;\n                    '],{})

# Unknown::unknown(([], {}))

# ROp::xor(['\n                        Rd = rvSext(Rs1 ^ Rs2);\n                    '],{})

# ROp::div(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = div_int32_t(Rs1, Rs2);\n                        } else {\n                            Rd_sd = div_int64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})

# ROp::pack(['\n                        int xlen = rvSelect(32, 64);\n                        Rd = rvSext(\n                            (bits(Rs2, xlen/2-1, 0) << (xlen / 2)) | \\\n                            bits(Rs1, xlen/2-1, 0)\n                        );\n                    '],{})

# ROp::min(['\n                        Rd_sd = std::min(rvSext(Rs1_sd), rvSext(Rs2_sd));\n                    '],{})

# ROp::sh2add(['\n                        Rd = rvSext((Rs1 << 2) + Rs2);\n                    '],{})

# ROp::xperm8(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = _rvk_emu_xperm8_32(Rs1_sd, Rs2_sd);\n                        } else {\n                            Rd_sd = _rvk_emu_xperm8_64(Rs1_sd, Rs2_sd);\n                        }\n                    '],{})

# ROp::xnor(['\n                        Rd = rvSext(~(Rs1 ^ Rs2));\n                    '],{})

# Unknown::unknown(([], {}))

# ROp::srl(['\n                        Rd = rvSext(rvZext(Rs1) >>\n                                    rvSelect(Rs2<4:0>, Rs2<5:0>));\n                    '],{})

# ROp::divu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd = (int32_t)divu_uint32_t(Rs1, Rs2);\n                        } else {\n                            Rd = divu_uint64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})

# ROp::czero_eqz(['\n                        Rd = rvSext(Rs2) == 0 ? 0 : rvSext(Rs1);\n                    '],{})

# ROp::sra(['\n                        Rd = rvSext(Rs1_sd) >> rvSelect(Rs2<4:0>, Rs2<5:0>);\n                    '],{})

# ROp::minu(['\n                        Rd = rvSext(std::min(rvZext(Rs1), rvZext(Rs2)));\n                    '],{})

# ROp::bext(["\n                        Rs2 &= (rvSelect(32, 64) - 1);\n                        // It doesn't need to sign ext because MSB is always 0\n                        Rd = (Rs1 >> Rs2) & 0x1;\n                    "],{})

# ROp::ror(['\n                        uint64_t xlen = rvSelect(32, 64);\n                        int shamt = Rs2 & (xlen - 1);\n                        Rd = rvSext((rvZext(Rs1) >> shamt)\n                            | (Rs1 << ((xlen - shamt) & (xlen - 1))));\n                    '],{})

# Unknown::unknown(([], {}))

# ROp::or(['\n                        Rd = rvSext(Rs1 | Rs2);\n                    '],{})

# ROp::rem(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = rem_int32_t(Rs1, Rs2);\n                        } else {\n                            Rd_sd = rem_int64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})

# ROp::max(['\n                        Rd_sd = std::max(rvSext(Rs1_sd), rvSext(Rs2_sd));\n                    '],{})

# ROp::sh3add(['\n                        Rd = rvSext((Rs1 << 3) + Rs2);\n                    '],{})

# ROp::orn(['\n                        Rd = rvSext(Rs1 | (~Rs2));\n                    '],{})

# Unknown::unknown(([], {}))

# ROp::and(['\n                        Rd = rvSext(Rs1 & Rs2);\n                    '],{})

# ROp::remu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd = (int32_t)remu_uint32_t(Rs1, Rs2);\n                        } else {\n                            Rd = remu_uint64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})

# ROp::packh(["\n                        // It doesn't need to sign ext as MSB is always 0\n                        Rd = (Rs2_ub << 8) | Rs1_ub;\n                    "],{})

# ROp::maxu(['\n                        Rd = rvSext(std::max(rvZext(Rs1), rvZext(Rs2)));\n                    '],{})

# ROp::czero_nez(['\n                        Rd = rvSext(Rs2) != 0 ? 0 : rvSext(Rs1);\n                    '],{})

# ROp::andn(['\n                        Rd = rvSext(Rs1 & (~Rs2));\n                    '],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# UOp::lui((['\n            Rd = (sext_20(imm) << 12);\n        '], {}))

# ROp::addw(['\n                            Rd_sd = Rs1_sw + Rs2_sw;\n                        '],{})

# ROp::mulw(['\n                            Rd_sd = (int32_t)(Rs1_sw*Rs2_sw);\n                        ', 'IntMultOp'],{})

# ROp::add_uw(['\n                            Rd = Rs1_uw + Rs2;\n                        '],{})

# ROp::subw(['\n                            Rd_sd = Rs1_sw - Rs2_sw;\n                        '],{})

# Unknown::unknown(([], {}))

# ROp::sllw(['\n                            Rd_sd = Rs1_sw << Rs2<4:0>;\n                        '],{})

# ROp::rolw(['\n                            int shamt = Rs2 & (32 - 1);\n                            Rd = (int32_t) ((Rs1_uw << shamt)\n                                | (Rs1_uw >> ((32 - shamt) & (32 - 1))));\n                        '],{})

# Unknown::unknown(([], {}))

# ROp::sh1add_uw(['\n                            Rd = (((uint64_t)Rs1_uw) << 1) + Rs2;\n                        '],{})

# Unknown::unknown(([], {}))

# ROp::divw(['\n                            Rd_sd = div_int32_t(Rs1, Rs2);\n                        ', 'IntDivOp'],{})

# ROp::packw(['\n                            Rd_sd = sext_32((Rs2_uh << 16) | Rs1_uh);\n                        '],{})

# ROp::sh2add_uw(['\n                            Rd = (((uint64_t)Rs1_uw) << 2) + Rs2;\n                        '],{})

# Unknown::unknown(([], {}))

# ROp::srlw(['\n                            Rd_sd = (int32_t)(Rs1_uw >> Rs2<4:0>);\n                        '],{})

# ROp::divuw(['\n                            Rd = sext_32(divu_uint32_t(Rs1, Rs2));\n                        ', 'IntDivOp'],{})

# ROp::sraw(['\n                            Rd_sd = Rs1_sw >> Rs2<4:0>;\n                        '],{})

# ROp::rorw(['\n                            int shamt = Rs2 & (32 - 1);\n                            Rd = (int32_t) ((Rs1_uw >> shamt)\n                                | (Rs1_uw << ((32 - shamt) & (32 - 1))));\n                        '],{})

# Unknown::unknown(([], {}))

# ROp::remw(['\n                            Rd_sd = rem_int32_t(Rs1, Rs2);\n                        ', 'IntDivOp'],{})

# ROp::sh3add_uw(['\n                            Rd = (((uint64_t)Rs1_uw) << 3) + Rs2;\n                        '],{})

# Unknown::unknown(([], {}))

# ROp::remuw(['\n                        Rd = sext_32(remu_uint32_t(Rs1, Rs2));\n                    ', 'IntDivOp'],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fmadd_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(freg(Fs1_bits)),\n                                         f32(freg(Fs2_bits)),\n                                         f32(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})

# FPROp::fmadd_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(freg(Fs1_bits)),\n                                         f64(freg(Fs2_bits)),\n                                         f64(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})

# FPROp::fmadd_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(freg(Fs1_bits)),\n                                         f16(freg(Fs2_bits)),\n                                         f16(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fmsub_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(freg(Fs1_bits)),\n                                    f32(freg(Fs2_bits)),\n                                    f32(f32(freg(Fs3_bits)).v ^\n                                        mask(31, 31))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})

# FPROp::fmsub_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(freg(Fs1_bits)),\n                                    f64(freg(Fs2_bits)),\n                                    f64(f64(freg(Fs3_bits)).v ^\n                                        mask(63, 63))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})

# FPROp::fmsub_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(freg(Fs1_bits)),\n                                    f16(freg(Fs2_bits)),\n                                    f16(f16(freg(Fs3_bits)).v ^\n                                        mask(15, 15))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fnmsub_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(f32(freg(Fs1_bits)).v ^\n                                             mask(31, 31)),\n                                         f32(freg(Fs2_bits)),\n                                         f32(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})

# FPROp::fnmsub_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(f64(freg(Fs1_bits)).v ^\n                                             mask(63, 63)),\n                                         f64(freg(Fs2_bits)),\n                                         f64(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})

# FPROp::fnmsub_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(f16(freg(Fs1_bits)).v ^\n                                             mask(15, 15)),\n                                         f16(freg(Fs2_bits)),\n                                         f16(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fnmadd_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(f32(freg(Fs1_bits)).v ^\n                                             mask(31, 31)),\n                                    f32(freg(Fs2_bits)),\n                                    f32(f32(freg(Fs3_bits)).v ^\n                                        mask(31, 31))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})

# FPROp::fnmadd_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(f64(freg(Fs1_bits)).v ^\n                                             mask(63, 63)),\n                                    f64(freg(Fs2_bits)),\n                                    f64(f64(freg(Fs3_bits)).v ^\n                                        mask(63, 63))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})

# FPROp::fnmadd_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(f16(freg(Fs1_bits)).v ^\n                                             mask(15, 15)),\n                                    f16(freg(Fs2_bits)),\n                                    f16(f16(freg(Fs3_bits)).v ^\n                                        mask(15, 15))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fadd_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_add(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})

# FPROp::fadd_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_add(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})

# FPROp::fadd_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_add(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})

# FPROp::fsub_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_sub(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})

# FPROp::fsub_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_sub(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})

# FPROp::fsub_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_sub(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})

# FPROp::fmul_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mul(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultOp'],{})

# FPROp::fmul_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mul(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultOp'],{})

# FPROp::fmul_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mul(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultOp'],{})

# FPROp::fdiv_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_div(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatDivOp'],{})

# FPROp::fdiv_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_div(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatDivOp'],{})

# FPROp::fdiv_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_div(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatDivOp'],{})

# FPROp::fsgnj_s(['\n                        auto sign = bits(unboxF32(Fs2_bits), 31);\n                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})

# FPROp::fsgnjn_s(['\n                        auto sign = ~bits(unboxF32(Fs2_bits), 31);\n                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})

# FPROp::fsgnjx_s(['\n                        auto sign = bits(\n                            unboxF32(Fs1_bits) ^ unboxF32(Fs2_bits), 31);\n                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fsgnj_d(['\n                        Fd_bits = insertBits(Fs2_bits, 62, 0, Fs1_bits);\n                    ', 'FloatMiscOp'],{})

# FPROp::fsgnjn_d(['\n                        Fd_bits = insertBits(~Fs2_bits, 62, 0, Fs1_bits);\n                    ', 'FloatMiscOp'],{})

# FPROp::fsgnjx_d(['\n                        Fd_bits = insertBits(\n                                Fs1_bits ^ Fs2_bits, 62, 0, Fs1_bits);\n                    ', 'FloatMiscOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fsgnj_h(['\n                        auto sign = bits(unboxF16(Fs2_bits), 15);\n                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})

# FPROp::fsgnjn_h(['\n                        auto sign = ~bits(unboxF16(Fs2_bits), 15);\n                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})

# FPROp::fsgnjx_h(['\n                        auto sign = bits(\n                            unboxF16(Fs1_bits) ^ unboxF16(Fs2_bits), 15);\n                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fmin_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        float32_t fd;\n                        bool less = f32_lt_quiet(fs1, fs2) ||\n                            (f32_eq(fs1, fs2) && bits(fs1.v, 31));\n\n                        fd = less || isNaNF32UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF32UI(fs1.v) && isNaNF32UI(fs2.v))\n                            fd = f32(defaultNaNF32UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})

# FPROp::fmax_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        float32_t fd;\n                        bool greater = f32_lt_quiet(fs2, fs1) ||\n                            (f32_eq(fs2, fs1) && bits(fs2.v, 31));\n\n                        fd = greater || isNaNF32UI(fs2.v) ? fs1: fs2;\n                        if (isNaNF32UI(fs1.v) && isNaNF32UI(fs2.v))\n                            fd = f32(defaultNaNF32UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})

# FPROp::fminm_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        bool less = f32_lt_quiet(fs1, fs2) ||\n                                    (f32_eq(fs2, fs1) && (fs1.v & F32_SIGN));\n                        if (isNaNF32UI(fs1.v) || isNaNF32UI(fs2.v)) {\n                            Fd_bits = freg(f32(defaultNaNF32UI)).v;\n                        }\n                        else {\n                            Fd_bits = less ? fs1.v : fs2.v;\n                        }\n                        ', 'FloatCmpOp'],{})

# FPROp::fmaxm_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        bool greater = f32_lt_quiet(fs2, fs1) ||\n                                    (f32_eq(fs2, fs1) && (fs2.v & F32_SIGN));\n                        if (isNaNF32UI(fs1.v) || isNaNF32UI(fs2.v)) {\n                            Fd_bits = freg(f32(defaultNaNF32UI)).v;\n                        }\n                        else {\n                            Fd_bits = greater ? fs1.v : fs2.v;\n                        }\n                        ', 'FloatCmpOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fmin_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        float64_t fd;\n                        bool less = f64_lt_quiet(fs1, fs2) ||\n                            (f64_eq(fs1, fs2) && bits(fs1.v, 63));\n\n                        fd = less || isNaNF64UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF64UI(fs1.v) && isNaNF64UI(fs2.v))\n                            fd = f64(defaultNaNF64UI);\n                        Fd_bits = freg(fd).v;\n                    ', 'FloatCmpOp'],{})

# FPROp::fmax_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        float64_t fd;\n                        bool greater = f64_lt_quiet(fs2, fs1) ||\n                            (f64_eq(fs2, fs1) && bits(fs2.v, 63));\n\n                        fd = greater || isNaNF64UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF64UI(fs1.v) && isNaNF64UI(fs2.v))\n                            fd = f64(defaultNaNF64UI);\n                        Fd_bits = freg(fd).v;\n                    ', 'FloatCmpOp'],{})

# FPROp::fminm_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        bool less = f64_lt_quiet(fs1, fs2) ||\n                                    (f64_eq(fs2, fs1) && (fs1.v & F64_SIGN));\n                        if (isNaNF64UI(fs1.v) || isNaNF64UI(fs2.v)) {\n                            Fd_bits = freg(f64(defaultNaNF64UI)).v;\n                        }\n                        else {\n                            Fd_bits = less ? fs1.v : fs2.v;\n                        }\n                    ', 'FloatCmpOp'],{})

# FPROp::fmaxm_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        bool greater = f64_lt_quiet(fs2, fs1) ||\n                                    (f64_eq(fs2, fs1) && (fs2.v & F64_SIGN));\n                        if (isNaNF64UI(fs1.v) || isNaNF64UI(fs2.v)) {\n                            Fd_bits = freg(f64(defaultNaNF64UI)).v;\n                        }\n                        else {\n                            Fd_bits = greater ? fs1.v : fs2.v;\n                        }\n                    ', 'FloatCmpOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fmin_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        float16_t fd;\n                        bool less = f16_lt_quiet(fs1, fs2) ||\n                            (f16_eq(fs1, fs2) && bits(fs1.v, 15));\n\n                        fd = less || isNaNF16UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF16UI(fs1.v) && isNaNF16UI(fs2.v))\n                            fd = f16(defaultNaNF16UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})

# FPROp::fmax_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        float16_t fd;\n                        bool greater = f16_lt_quiet(fs2, fs1) ||\n                            (f16_eq(fs2, fs1) && bits(fs2.v, 15));\n\n                        fd = greater || isNaNF16UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF16UI(fs1.v) && isNaNF16UI(fs2.v))\n                            fd = f16(defaultNaNF16UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})

# FPROp::fminm_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        bool less = f16_lt_quiet(fs1, fs2) ||\n                                    (f16_eq(fs2, fs1) && (fs1.v & F16_SIGN));\n                        if (isNaNF16UI(fs1.v) || isNaNF16UI(fs2.v)) {\n                            Fd_bits = freg(f16(defaultNaNF16UI)).v;\n                        }\n                        else {\n                            Fd_bits = less ? fs1.v : fs2.v;\n                        }\n                        ', 'FloatCmpOp'],{})

# FPROp::fmaxm_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        bool greater = f16_lt_quiet(fs2, fs1) ||\n                                    (f16_eq(fs2, fs1) && (fs2.v & F16_SIGN));\n                        if (isNaNF16UI(fs1.v) || isNaNF16UI(fs2.v))\n                            Fd_bits = freg(f16(defaultNaNF16UI)).v;\n                        else\n                            Fd_bits = greater ? fs1.v : fs2.v;\n                        ', 'FloatCmpOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fcvt_s_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_to_f32(f64(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# FPROp::fcvt_s_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_to_f32(f16(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# FPROp::fround_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_roundToInt(\n                            f32(freg(Fs1_bits)), rm, false));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# FPROp::froundnx_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_roundToInt(\n                            f32(freg(Fs1_bits)), rm, true));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fcvt_d_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_to_f64(f32(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# FPROp::fcvt_d_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_to_f64(f16(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# FPROp::fround_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_roundToInt(\n                            f64(freg(Fs1_bits)), rm, false));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# FPROp::froundnx_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_roundToInt(\n                            f64(freg(Fs1_bits)), rm, true));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fcvt_h_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_to_f16(f32(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# FPROp::fcvt_h_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_to_f16(f64(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# FPROp::fround_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_roundToInt(\n                            f16(freg(Fs1_bits)), rm, false));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# FPROp::froundnx_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_roundToInt(\n                            f16(freg(Fs1_bits)), rm, true));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))


# FPROp::fle_s(['\n                        Rd = f32_le(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# FPROp::flt_s(['\n                        Rd = f32_lt(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# FPROp::feq_s(['\n                        Rd = f32_eq(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# FPROp::fleq_s(['\n                        Rd = f32_le_quiet(f32(freg(Fs1_bits)),\n                            f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# FPROp::fltq_s(['\n                        Rd = f32_lt_quiet(f32(freg(Fs1_bits)),\n                            f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fle_d(['\n                        Rd = f64_le(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# FPROp::flt_d(['\n                        Rd = f64_lt(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# FPROp::feq_d(['\n                        Rd = f64_eq(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# FPROp::fleq_d(['\n                        Rd = f64_le_quiet(f64(freg(Fs1_bits)),\n                            f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# FPROp::fltq_d(['\n                        Rd = f64_lt_quiet(f64(freg(Fs1_bits)),\n                            f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fle_h(['\n                        Rd = f16_le(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# FPROp::flt_h(['\n                        Rd = f16_lt(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# FPROp::feq_h(['\n                        Rd = f16_eq(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# FPROp::fleq_h(['\n                        Rd = f16_le_quiet(f16(freg(Fs1_bits)),\n                            f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# FPROp::fltq_h(['\n                        Rd = f16_lt_quiet(f16(freg(Fs1_bits)),\n                            f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fmvp_d_x(['\n                            ui64_f64 ui;\n                            ui.ui = ((uint64_t)Rs2) << 32;\n                            ui.ui |= (uint32_t)Rs1;\n                            Fd_bits = freg(f64(ui.ui)).v;\n                        ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fcvt_w_s(['\n                        RM_REQUIRED;\n                        Rd_sd = sext_32(f32_to_i32(f32(freg(Fs1_bits)), rm,\n                                                    true));\n                    ', 'FloatCvtOp'],{})

# FPROp::fcvt_wu_s(['\n                        RM_REQUIRED;\n                        Rd = sext_32(f32_to_ui32(f32(freg(Fs1_bits)), rm,\n                                                  true));\n                    ', 'FloatCvtOp'],{})

# FPROp::fcvt_l_s(['\n                            RM_REQUIRED;\n                            Rd_sd = f32_to_i64(f32(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fcvt_lu_s(['\n                            RM_REQUIRED;\n                            Rd = f32_to_ui64(f32(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fcvt_w_d(['\n                        RM_REQUIRED;\n                        Rd_sd = sext_32(f64_to_i32(f64(freg(Fs1_bits)), rm,\n                                                    true));\n                    ', 'FloatCvtOp'],{})

# FPROp::fcvt_wu_d(['\n                        RM_REQUIRED;\n                        Rd = sext_32(f64_to_ui32(f64(freg(Fs1_bits)), rm,\n                                                  true));\n                    ', 'FloatCvtOp'],{})

# FPROp::fcvt_l_d(['\n                            RM_REQUIRED;\n                            Rd_sd = f64_to_i64(f64(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fcvt_lu_d(['\n                            RM_REQUIRED;\n                            Rd = f64_to_ui64(f64(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fcvtmod_w_d(['\n                        RM_REQUIRED;\n\n                        uint64_t a = f64(freg(Fs1_bits)).v;\n\n                        uint32_t sign = signF64UI(a);\n                        uint32_t exp  = expF64UI(a);\n                        uint64_t frac = fracF64UI(a);\n\n                        bool inexact = false;\n                        bool invalid = false;\n\n                        if (exp == 0) {\n                            inexact = (frac != 0);\n                            frac = 0;\n                        } else if (exp == 0x7ff) {\n                            \n                            invalid = true;\n                            frac = 0;\n                        } else {\n                            int true_exp = exp - 1023;\n                            int shift = true_exp - 52;\n\n                            \n                            frac |= 1ull << 52;\n\n                            \n                            if (shift >= 64) {\n                                \n                                frac = 0;\n                            } else  if ((shift >= 0) && (shift < 64)) {\n                                \n                                frac <<= shift;\n                            } else if ((shift > -64) && (shift < 0)) {\n                                \n                                inexact = (frac << (64 + shift)) != 0;\n                                frac >>= -shift;\n                            } else {\n                                \n                                frac = 0;\n                                inexact = true;\n                            }\n\n                            \n                            if (true_exp > 31 || frac\n                                > (sign ? 0x80000000ull : 0x7fffffff)) {\n                                \n                                invalid = true;\n                                inexact = false;  \n                            }\n\n                            \n                            if (sign) {\n                                frac = -frac;\n                            }\n                        }\n\n                        Rd = sext_32(frac);\n                        softfloat_exceptionFlags =\n                            (inexact ? softfloat_flag_inexact : 0) |\n                            (invalid ? softfloat_flag_invalid : 0);\n                    ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fcvt_w_h(['\n                        RM_REQUIRED;\n                        Rd_sd = sext_32(f16_to_i32(f16(freg(Fs1_bits)), rm,\n                                                    true));\n                    ', 'FloatCvtOp'],{})

# FPROp::fcvt_wu_h(['\n                        RM_REQUIRED;\n                        Rd = sext_32(f16_to_ui32(f16(freg(Fs1_bits)), rm,\n                                                  true));\n                    ', 'FloatCvtOp'],{})

# FPROp::fcvt_l_h(['\n                            RM_REQUIRED;\n                            Rd_sd = f16_to_i64(f16(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fcvt_lu_h(['\n                            RM_REQUIRED;\n                            Rd = f16_to_ui64(f16(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fcvt_s_w(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(i32_to_f32(Rs1_sw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})

# FPROp::fcvt_s_wu(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(ui32_to_f32(Rs1_uw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})

# FPROp::fcvt_s_l(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(i64_to_f32(Rs1_ud));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fcvt_s_lu(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(ui64_to_f32(Rs1));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fcvt_d_w(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(i32_to_f64(Rs1_sw));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# FPROp::fcvt_d_wu(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(ui32_to_f64(Rs1_uw));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# FPROp::fcvt_d_l(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(i64_to_f64(Rs1_sd));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fcvt_d_lu(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(ui64_to_f64(Rs1));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fcvt_h_w(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(i32_to_f16((int32_t)Rs1_sw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})

# FPROp::fcvt_h_wu(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(ui32_to_f16((uint32_t)Rs1_uw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})

# FPROp::fcvt_h_l(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(i64_to_f16(Rs1_ud));\n                            Fd_bits = fd.v;\n                            ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fcvt_h_lu(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(ui64_to_f16(Rs1));\n                            Fd_bits = fd.v;\n                            ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fmv_x_w(['\n                        uint64_t result = (uint32_t)Fs1_bits;\n                        if ((result&0x80000000) != 0) {\n                            result |= (0xFFFFFFFFULL << 32);\n                        }\n                        Rd = result;\n                    ', 'FloatCvtOp'],{})

# FPROp::fclass_s(['\n                        Rd = rvSext(f32_classify(f32(freg(Fs1_bits))));\n                    ', 'FloatMiscOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fmv_x_d(['\n                                Rd = freg(Fs1_bits).v;\n                            ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fmvh_x_d(['\n                                ui64_f64 ui;\n                                ui.f = f64(freg(Fs1_bits));\n                                Rd = sext_32(ui.ui >> 32);\n                            ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fclass_d(['\n                        Rd = f64_classify(f64(freg(Fs1_bits)));\n                    ', 'FloatMiscOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fmv_x_h(['\n                        uint64_t result = (uint16_t)Fs1_bits;\n                        if ((result&0x8000) != 0) {\n                            result |= (0xFFFFFFFFFFFFULL << 16);\n                        }\n                        Rd = result;\n                    ', 'FloatCvtOp'],{})

# FPROp::fclass_h(['\n                        Rd = f16_classify(f16(freg(Fs1_bits)));\n                    ', 'FloatMiscOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fmv_w_x(['\n                            freg_t fd;\n                            fd = freg(f32(Rs1_uw));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})

# FPROp::fli_s(['\n                            static const uint32_t imm[32] = {\n                                [0b00000] = 0xbf800000,  \n                                [0b00001] = 0x00800000,  \n                                [0b00010] = 0x37800000,  \n                                [0b00011] = 0x38000000,  \n                                [0b00100] = 0x3b800000,  \n                                [0b00101] = 0x3c000000,  \n                                [0b00110] = 0x3d800000,  \n                                [0b00111] = 0x3e000000,  \n                                [0b01000] = 0x3e800000,  \n                                [0b01001] = 0x3ea00000,  \n                                [0b01010] = 0x3ec00000,  \n                                [0b01011] = 0x3ee00000,  \n                                [0b01100] = 0x3f000000,  \n                                [0b01101] = 0x3f200000,  \n                                [0b01110] = 0x3f400000,  \n                                [0b01111] = 0x3f600000,  \n                                [0b10000] = 0x3f800000,  \n                                [0b10001] = 0x3fa00000,  \n                                [0b10010] = 0x3fc00000,  \n                                [0b10011] = 0x3fe00000,  \n                                [0b10100] = 0x40000000,  \n                                [0b10101] = 0x40200000,  \n                                [0b10110] = 0x40400000,  \n                                [0b10111] = 0x40800000,  \n                                [0b11000] = 0x41000000,  \n                                [0b11001] = 0x41800000,  \n                                [0b11010] = 0x43000000,  \n                                [0b11011] = 0x43800000,  \n                                [0b11100] = 0x47000000,  \n                                [0b11101] = 0x47800000,  \n                                [0b11110] = 0x7f800000,  \n                                [0b11111] = defaultNaNF32UI\n                            };\n                            freg_t fd;\n                            fd = freg(f32(imm[RS1]));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fmv_d_x(['\n                            freg_t fd;\n                            fd = freg(f64(Rs1));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fli_d(['\n                        static const uint64_t imm[32] = {\n                            [0b00000] = 0xbff0000000000000ull,  \n                            [0b00001] = 0x0010000000000000ull,  \n                            [0b00010] = 0x3ef0000000000000ull,  \n                            [0b00011] = 0x3f00000000000000ull,  \n                            [0b00100] = 0x3f70000000000000ull,  \n                            [0b00101] = 0x3f80000000000000ull,  \n                            [0b00110] = 0x3fb0000000000000ull,  \n                            [0b00111] = 0x3fc0000000000000ull,  \n                            [0b01000] = 0x3fd0000000000000ull,  \n                            [0b01001] = 0x3fd4000000000000ull,  \n                            [0b01010] = 0x3fd8000000000000ull,  \n                            [0b01011] = 0x3fdc000000000000ull,  \n                            [0b01100] = 0x3fe0000000000000ull,  \n                            [0b01101] = 0x3fe4000000000000ull,  \n                            [0b01110] = 0x3fe8000000000000ull,  \n                            [0b01111] = 0x3fec000000000000ull,  \n                            [0b10000] = 0x3ff0000000000000ull,  \n                            [0b10001] = 0x3ff4000000000000ull,  \n                            [0b10010] = 0x3ff8000000000000ull,  \n                            [0b10011] = 0x3ffc000000000000ull,  \n                            [0b10100] = 0x4000000000000000ull,  \n                            [0b10101] = 0x4004000000000000ull,  \n                            [0b10110] = 0x4008000000000000ull,  \n                            [0b10111] = 0x4010000000000000ull,  \n                            [0b11000] = 0x4020000000000000ull,  \n                            [0b11001] = 0x4030000000000000ull,  \n                            [0b11010] = 0x4060000000000000ull,  \n                            [0b11011] = 0x4070000000000000ull,  \n                            [0b11100] = 0x40e0000000000000ull,  \n                            [0b11101] = 0x40f0000000000000ull,  \n                            [0b11110] = 0x7ff0000000000000ull,  \n                            [0b11111] = defaultNaNF64UI\n                        };\n                        freg_t fd;\n                        fd = freg(f64(imm[RS1]));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# FPROp::fmv_h_x(['\n                        freg_t fd;\n                        fd = freg(f16(Rs1_uh));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# FPROp::fli_h(['\n                        static const uint16_t imm[32] = {\n                            [0b00000] = 0xbc00,  \n                            [0b00001] = 0x0400,  \n                            [0b00010] = 0x0100,  \n                            [0b00011] = 0x0200,  \n                            [0b00100] = 0x1c00,  \n                            [0b00101] = 0x2000,  \n                            [0b00110] = 0x2c00,  \n                            [0b00111] = 0x3000,  \n                            [0b01000] = 0x3400,  \n                            [0b01001] = 0x3500,  \n                            [0b01010] = 0x3600,  \n                            [0b01011] = 0x3700,  \n                            [0b01100] = 0x3800,  \n                            [0b01101] = 0x3900,  \n                            [0b01110] = 0x3a00,  \n                            [0b01111] = 0x3b00,  \n                            [0b10000] = 0x3c00,  \n                            [0b10001] = 0x3d00,  \n                            [0b10010] = 0x3e00,  \n                            [0b10011] = 0x3f00,  \n                            [0b10100] = 0x4000,  \n                            [0b10101] = 0x4100,  \n                            [0b10110] = 0x4200,  \n                            [0b10111] = 0x4400,  \n                            [0b11000] = 0x4800,  \n                            [0b11001] = 0x4c00,  \n                            [0b11010] = 0x5800,  \n                            [0b11011] = 0x5c00,  \n                            [0b11100] = 0x7800,  \n                            [0b11101] = 0x7c00,  \n                            [0b11110] = 0x7c00,  \n                            [0b11111] = defaultNaNF16UI\n                        };\n                        freg_t fd;\n                        fd = freg(f16(imm[RS1]));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntFormat::vadd_vv(['\n                        Vd_vu[i] = Vs2_vu[i] + Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntFormat::vandn_vv(['\n                        Vd_vu[i] = Vs2_vu[i] & (~Vs1_vu[i]);\n                    ', 'OPIVV', 'SimdAluOp'],{})


# VectorIntFormat::vsub_vv(['\n                        Vd_vu[i] = Vs2_vu[i] - Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntFormat::vminu_vv(['\n                        Vd_vu[i] = Vs2_vu[i] < Vs1_vu[i] ?\n                                Vs2_vu[i] : Vs1_vu[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntFormat::vmin_vv(['\n                        Vd_vi[i] = Vs2_vi[i] < Vs1_vi[i] ?\n                                Vs2_vi[i] : Vs1_vi[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntFormat::vmaxu_vv(['\n                        Vd_vu[i] = Vs2_vu[i] > Vs1_vu[i] ?\n                                Vs2_vu[i] : Vs1_vu[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntFormat::vmax_vv(['\n                        Vd_vi[i] = Vs2_vi[i] > Vs1_vi[i] ?\n                                Vs2_vi[i] : Vs1_vi[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntFormat::vand_vv(['\n                        Vd_vu[i] = Vs2_vu[i] & Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAluOp'],{})


# VectorIntFormat::vor_vv(['\n                        Vd_vu[i] = Vs2_vu[i] | Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAluOp'],{})


# VectorIntFormat::vxor_vv(['\n                        Vd_vu[i] = Vs2_vu[i] ^ Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAluOp'],{})


# VectorGatherFormat::vrgather_vv((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint64_t idx = Vs1_vu[i]\n                                - vs2_elems * vs2_idx;\n                            if (Vs1_vu[i] >= vlmax)\n                                Vd_vu[i] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVV', 'SimdMiscOp'], {}))


# VectorGatherFormat::vrgatherei16_vv((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint32_t idx = Vs1_uh[i + vs1_bias]\n                                - vs2_elems * vs2_idx;\n                            if (Vs1_uh[i + vs1_bias] >= vlmax)\n                                Vd_vu[i + vd_bias] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i + vd_bias] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVV', 'SimdMiscOp'], {}))


# VectorIntFormat::vadc_vvm(['\n                            Vd_vi[i] = Vs2_vi[i] + Vs1_vi[i]\n                                    + elem_mask(v0, ei);\n                        ', 'OPIVV', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vsbc_vvm(['\n                            Vd_vi[i] = Vs2_vi[i] - Vs1_vi[i]\n                                    - elem_mask(v0, ei);\n                        ', 'OPIVV', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vror_vv(['\n                        Vd_vu[i] =   (Vs2_vu[i] >> (Vs1_vu[i] & (sew - 1)))\n                                   | (Vs2_vu[i] <<\n                                        ((sew - Vs1_vu[i]) & (sew - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vrol_vv(['\n                        Vd_vu[i] =   (Vs2_vu[i] << (Vs1_vu[i] & (sew - 1)))\n                                   | (Vs2_vu[i] >>\n                                        ((sew - Vs1_vu[i]) & (sew - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vmerge_vvm(['\n                            Vd_vu[i] = elem_mask(v0, ei)\n                                    ? Vs1_vu[i]\n                                    : Vs2_vu[i];\n                        ', 'OPIVV', 'SimdMiscOp'],{})


# VectorIntFormat::vmv_v_v(['\n                                Vd_vu[i] = Vs1_vu[i];\n                            ', 'OPIVV', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntVxsatFormat::vsaddu_vv(['\n                        Vd_vu[i] = sat_addu_vu(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsadd_vv(['\n                        Vd_vu[i] = sat_add_vi(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vssubu_vv(['\n                        Vd_vu[i] = sat_subu_vu(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vssub_vv(['\n                        Vd_vu[i] = sat_sub_vi(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsmul_vv(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        bool overflow = Vs1_vi[i] == Vs2_vi[i] &&\n                                        Vs1_vi[i] == min;\n                        __int128_t result = (__int128_t)Vs1_vi[i] *\n                                            (__int128_t)Vs2_vi[i];\n                        result = int_rounding___int128_t(\n                            result, 0 , sew - 1);\n                        result = result >> (sew - 1);\n                        if (overflow) {\n                            result = max;\n                            *vxsatptr = true;\n                        }\n\n                        Vd_vi[i] = (vi)result;\n                    ', 'OPIVV', 'SimdMultOp'],{})


# VectorIntFormat::vsll_vv(['\n                        Vd_vu[i] = Vs2_vu[i] << (Vs1_vu[i] & (sew - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vsrl_vv(['\n                        Vd_vu[i] = Vs2_vu[i] >> (Vs1_vu[i] & (sew - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vsra_vv(['\n                        Vd_vi[i] = Vs2_vi[i] >> (Vs1_vu[i] & (sew - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vssrl_vv(['\n                        int sh = Vs1_vu[i] & (sew - 1);\n                        __uint128_t val = Vs2_vu[i];\n\n                        val = int_rounding___uint128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vu[i] = val >> sh;\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vssra_vv(['\n                        int sh = Vs1_vi[i] & (sew - 1);\n                        __int128_t val = Vs2_vi[i];\n\n                        val = int_rounding___int128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vi[i] = val >> sh;\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorReduceIntWideningFormat::vwredsumu_vs(['\n                        Vd_vwu[0] = reduce_loop(std::plus_vwu(),\n                            Vs1_vwu, Vs2_vu);\n                    ', 'OPIVV', 'SimdReduceAddOp'],{})


# VectorReduceIntWideningFormat::vwredsum_vs(['\n                        Vd_vwu[0] = reduce_loop(std::plus_vwi(),\n                            Vs1_vwi, Vs2_vi);\n                    ', 'OPIVV', 'SimdReduceAddOp'],{})


# VectorIntMaskFormat::vmadc_vvm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vu[i], Vs1_vu[i],\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmadc_vv(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vu[i], Vs1_vu[i]));\n                        ', 'OPIVV', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmsbc_vvm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Vs1_vi[i],\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmsbc_vv(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Vs1_vi[i]));\n                        ', 'OPIVV', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmseq_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] == Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsne_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] != Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsltu_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] < Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmslt_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] < Vs1_vi[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsleu_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] <= Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsle_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] <= Vs1_vi[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntNarrowingFormat::vnsrl_wv(['\n                        Vd_vu[i + offset] = (vu)(Vs2_vwu[i] >>\n                            ((vwu)Vs1_vu[i + offset] & (sew * 2 - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnsra_wv(['\n                        Vd_vi[i + offset] = (vi)(Vs2_vwi[i] >>\n                            ((vwu)Vs1_vu[i + offset] & (sew * 2 - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnclipu_wv(['\n                        vu max = std::numeric_limits_vu::max();\n                        uint64_t sign_mask =\n                            std::numeric_limits_uint64_t::max() << sew;\n                        __uint128_t res = Vs2_vwu[i];\n                        unsigned shift = Vs1_vu[i + offset] & ((sew * 2) - 1);\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res & sign_mask) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vu[i + offset] = (vu)res;\n                    ', 'OPIVV', 'SimdCvtOp'],{})


# VectorIntNarrowingFormat::vnclip_wv(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        __int128_t res = Vs2_vwi[i];\n                        unsigned shift = Vs1_vi[i + offset] & ((sew * 2) - 1);\n\n                        res = int_rounding___int128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res < min) {\n                            res = min;\n                            // TODO: vxsat\n                        } else if (res > max) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vi[i + offset] = (vi)res;\n                    ', 'OPIVV', 'SimdCvtOp'],{})


# VectorIntWideningFormat::vwsll_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) <<\n                            (vwu(Vs1_vu[i + offset]) & ((vwu(sew) << 1) - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatFormat::vfadd_vv((['\n                    auto fd = fadd_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatAddOp'], {}))


# VectorReduceFloatFormat::vfredusum_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fadd_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceAddOp'], {}))


# VectorFloatFormat::vfsub_vv((['\n                    auto fd = fsub_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatAddOp'], {}))


# VectorReduceFloatFormat::vfredosum_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fadd_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceAddOp', 'IsSerializeAfter'], {}))


# VectorFloatFormat::vfmin_vv((['\n                    auto fd = fmin_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatCmpOp'], {}))


# VectorReduceFloatFormat::vfredmin_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fmin_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceCmpOp'], {}))


# VectorFloatFormat::vfmax_vv((['\n                    auto fd = fmax_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatCmpOp'], {}))


# VectorReduceFloatFormat::vfredmax_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fmax_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceCmpOp'], {}))


# VectorFloatFormat::vfsgnj_vv((['\n                    Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                         ftype_et(Vs1_vu[i]),\n                                         false, false).v;\n                ', 'OPFVV', 'SimdFloatCvtOp'], {}))


# VectorFloatFormat::vfsgnjn_vv((['\n                    Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                         ftype_et(Vs1_vu[i]),\n                                         true, false).v;\n                ', 'OPFVV', 'SimdFloatCvtOp'], {}))


# VectorFloatFormat::vfsgnjx_vv((['\n                    Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                         ftype_et(Vs1_vu[i]),\n                                         false, true).v;\n                ', 'OPFVV', 'SimdFloatCvtOp'], {}))


# VectorNonSplitFormat::vfmv_f_s((['\n                            freg_t fd = freg(ftype_et(Vs2_vu[0]));\n                            Fd_bits = fd.v;\n                        ', 'OPFVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))


# VectorFloatCvtFormat::vfcvt_f_xu_v(['\n                            auto fd = ui_to_f_et(Vs2_vu[i]);\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatCvtFormat::vfcvt_f_x_v(['\n                            auto fd = i_to_f_et(Vs2_vu[i]);\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatCvtFormat::vfcvt_rtz_xu_f_v(['\n                            Vd_vu[i] = f_to_ui_et(ftype_et(Vs2_vu[i]),\n                                                   softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatCvtFormat::vfcvt_rtz_x_f_v(['\n                            Vd_vu[i] = f_to_i_et(ftype_et(Vs2_vu[i]),\n                                                  softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatWideningCvtFormat::vfwcvt_f_xu_v(['\n                            auto fd = ui_to_wf_vu(Vs2_vu[i + offset]);\n                            Vd_vwu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatWideningCvtFormat::vfwcvt_f_x_v(['\n                            auto fd = i_to_wf_vu(Vs2_vu[i + offset]);\n                            Vd_vwu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatWideningCvtFormat::vfwcvt_f_f_v(['\n                            auto fd = f_to_wf_et(\n                                ftype_et(Vs2_vu[i + offset]));\n                            Vd_vwu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatWideningCvtFormat::vfwcvt_rtz_xu_f_v(['\n                            Vd_vwu[i] = f_to_wui_et(\n                                ftype_et(Vs2_vu[i + offset]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatWideningCvtFormat::vfwcvt_rtz_x_f_v(['\n                            Vd_vwu[i] = f_to_wi_et(\n                                ftype_et(Vs2_vu[i + offset]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatNarrowingCvtFormat::vfncvt_f_xu_w(['\n                            auto fd = ui_to_nf_et(Vs2_vwu[i]);\n                            Vd_vu[i + offset] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatNarrowingCvtFormat::vfncvt_f_x_w(['\n                            auto fd = i_to_nf_et(Vs2_vwu[i]);\n                            Vd_vu[i + offset] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatNarrowingCvtFormat::vfncvt_f_f_w(['\n                            auto fd = f_to_nf_et(ftype_ewt(Vs2_vwu[i]));\n                            Vd_vu[i + offset] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatNarrowingCvtFormat::vfncvt_rtz_xu_f_w(['\n                            Vd_vu[i + offset] = f_to_nui_vu(\n                                ftype_ewt(Vs2_vwu[i]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatNarrowingCvtFormat::vfncvt_rtz_x_f_w(['\n                            Vd_vu[i + offset] = f_to_ni_vu(\n                                ftype_ewt(Vs2_vwu[i]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatCvtFormat::vfsqrt_v(['\n                            auto fd = fsqrt_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatSqrtOp'],{})


# VectorFloatCvtFormat::vfrsqrt7_v(['\n                            auto fd = frsqrte7_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatSqrtOp'],{})


# VectorFloatCvtFormat::vfrec7_v(['\n                            auto fd = frecip7_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatDivOp'],{})


# VectorFloatCvtFormat::vfclass_v(['\n                            auto fd = fclassify_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatMaskFormat::vmfeq_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            feq_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfle_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            fle_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmflt_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            flt_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfne_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            !feq_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


# VectorFloatFormat::vfdiv_vv(['\n                        auto fd = fdiv_et(ftype_et(Vs2_vu[i]),\n                                           ftype_et(Vs1_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatDivOp'],{})


# VectorFloatFormat::vfmul_vv(['\n                        auto fd = fmul_et(ftype_et(Vs2_vu[i]),\n                                           ftype_et(Vs1_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultOp'],{})


# VectorFloatFormat::vfmadd_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmadd_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_et(Vs1_vu[i]),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmsub_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_et(Vs1_vu[i]),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmsub_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmacc_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]),\n                                            ftype_et(Vs3_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmacc_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs1_vu[i])),\n                                            ftype_et(Vs2_vu[i]),\n                                            fneg(ftype_et(Vs3_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmsac_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]),\n                                            fneg(ftype_et(Vs3_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmsac_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs1_vu[i])),\n                                            ftype_et(Vs2_vu[i]),\n                                            ftype_et(Vs3_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorReduceFloatWideningFormat::vfwredusum_vs((['\n                        Vd_vwu[0] = reduce_loop(\n                            [](const vwu& src1, const vu& src2) {\n                                return fadd_ewt(\n                                    ftype_ewt(src1),\n                                    f_to_wf_et(ftype_et(src2))\n                                );\n                            }, Vs1_vwu, Vs2_vu);\n                    ', 'OPFVV', 'SimdFloatReduceAddOp'], {}))


# VectorReduceFloatWideningFormat::vfwredosum_vs((['\n                        Vd_vwu[0] = reduce_loop(\n                            [](const vwu& src1, const vu& src2) {\n                                return fadd_ewt(\n                                    ftype_ewt(src1),\n                                    f_to_wf_et(ftype_et(src2))\n                                );\n                            }, Vs1_vwu, Vs2_vu);\n                    ', 'OPFVV', 'SimdFloatReduceAddOp', 'IsSerializeAfter'], {}))


# VectorFloatWideningFormat::vfwadd_vv(['\n                        auto fd = fadd_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwsub_vv(['\n                        auto fd = fsub_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwadd_wv(['\n                        auto fd = fadd_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwsub_wv(['\n                        auto fd = fsub_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwmul_vv(['\n                        auto fd = fmul_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultOp'],{})


# VectorFloatWideningFormat::vfwmacc_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_et(Vs1_vu[i + offset])),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwnmacc_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_et(Vs1_vu[i + offset]))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwmsac_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_et(Vs1_vu[i + offset])),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwnmsac_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_et(Vs1_vu[i + offset]))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# Unknown::unknown(([], {}))

# VectorReduceIntFormat::vredsum_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::plus_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAddOp'],{})


# VectorReduceIntFormat::vredand_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::bit_and_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAluOp'],{})


# VectorReduceIntFormat::vredor_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::bit_or_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAluOp'],{})


# VectorReduceIntFormat::vredxor_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::bit_xor_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAluOp'],{})


# VectorReduceIntFormat::vredminu_vs(['\n                        Vd_vu[0] =\n                            reduce_loop([](const vu& src1, const vu& src2) {\n                                return std::min_vu(src1, src2);\n                            }, Vs1_vu, Vs2_vu);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


# VectorReduceIntFormat::vredmin_vs(['\n                        Vd_vi[0] =\n                            reduce_loop([](const vi& src1, const vi& src2) {\n                                return std::min_vi(src1, src2);\n                            }, Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


# VectorReduceIntFormat::vredmaxu_vs(['\n                        Vd_vu[0] =\n                            reduce_loop([](const vu& src1, const vu& src2) {\n                                return std::max_vu(src1, src2);\n                            }, Vs1_vu, Vs2_vu);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


# VectorReduceIntFormat::vredmax_vs(['\n                        Vd_vi[0] =\n                            reduce_loop([](const vi& src1, const vi& src2) {\n                                return std::max_vi(src1, src2);\n                            }, Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


# VectorIntFormat::vaaddu_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] + Vs1_vu[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntFormat::vaadd_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] + Vs1_vi[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntFormat::vasubu_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] - Vs1_vu[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntFormat::vasub_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] - Vs1_vi[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntFormat::vclmul_vv(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Vs1_vu[i];\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 0; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 << j;\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vclmulh_vv(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Vs1_vu[i];\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 1; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 >> (64-j);\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorNonSplitFormat::vmv_x_s((['\n                            Rd_ud = Vs2_vi[0];\n                        ', 'OPMVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# Vector1Vs1RdMaskFormat::vcpop_m((['\n                        uint64_t popcount = 0;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if(this->vm){\n                                popcount += vs2_lsb;\n                            }else{\n                                bool do_mask = elem_mask(v0, i);\n                                popcount += (vs2_lsb && do_mask);\n                            }\n                        }\n                        Rd_vu = popcount;\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# Vector1Vs1RdMaskFormat::vfirst_m((['\n                        int64_t pos = -1;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            if(this->vm == 0){\n                                if(elem_mask(v0, i)==0){\n                                    continue;\n                                }\n                            }\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (vs2_lsb) {\n                                pos = i;\n                                break;\n                            }\n                        }\n                        Rd_vu = pos;\n                    ', 'OPMVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# VectorIntExtFormat::vzext_vf8(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vu[i] = Vs2_vextu[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


# VectorIntExtFormat::vsext_vf8(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vi[i] = Vs2_vext[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


# VectorIntExtFormat::vzext_vf4(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vu[i] = Vs2_vextu[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


# VectorIntExtFormat::vsext_vf4(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vi[i] = Vs2_vext[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


# VectorIntExtFormat::vzext_vf2(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vu[i] = Vs2_vextu[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


# VectorIntExtFormat::vsext_vf2(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vi[i] = Vs2_vext[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


# Unknown::unknown(([], {}))

# Vector1Vs1VdMaskFormat::vmsbf_m((['\n                        bool has_one = false;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (this->vm || elem_mask(v0, i)){\n                                uint64_t res = 0;\n                                if (!has_one && !vs2_lsb) {\n                                    res = 1;\n                                } else if (!has_one && vs2_lsb) {\n                                    has_one = true;\n                                }\n                                Vd_ub[i/8] = ASSIGN_VD_BIT(i, res);\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# Vector1Vs1VdMaskFormat::vmsof_m((['\n                        bool has_one = false;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (this->vm || elem_mask(v0, i)){\n                                uint64_t res = 0;\n                                if (!has_one && vs2_lsb) {\n                                    has_one = true;\n                                    res = 1;\n                                }\n                                Vd_ub[i/8] = ASSIGN_VD_BIT(i, res);\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# Vector1Vs1VdMaskFormat::vmsif_m((['\n                        bool has_one = false;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (this->vm || elem_mask(v0, i)){\n                                uint64_t res = 0;\n                                if (!has_one && !vs2_lsb) {\n                                    res = 1;\n                                } else if (!has_one && vs2_lsb) {\n                                    has_one = true;\n                                    res = 1;\n                                }\n                                Vd_ub[i/8] = ASSIGN_VD_BIT(i, res);\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# ViotaFormat::viota_m((['\n                        if (this->vm || elem_mask(v0, ei)) {\n                            Vd_vu[i] = *cnt;\n                            if (elem_mask(Vs2_vu, ei)) {\n                                *cnt = *cnt+1;\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# VectorIntFormat::vid_v((['\n                        Vd_vu[i] = ei;\n                    ', 'OPMVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# VectorCompressFormat::vcompress_vm(['\n                        static uint64_t vcompress_cnt;\n                        static uint64_t vcompress_buf[65536];\n                        if(this->microIdx == 0) {\n                            vcompress_cnt = 0;\n                        }\n                        for (uint32_t i = 0; i < microVl; i++) {\n                            uint32_t num_regs = vtype_regs_per_group(vtype);\n                            uint32_t ei = i + num_elements_reg(vtype, vlen) *\n                                (this->microIdx % num_regs);\n                            if (elem_mask(Vs1_vu, ei) &&\n                                this->microIdx < num_regs) {\n                                vcompress_buf[vcompress_cnt] = Vs2_vu[i];\n                                Vd_vu[i] = vcompress_buf[vcompress_cnt];\n                                vcompress_cnt ++;\n                            }\n                            if (ei < vcompress_cnt &&\n                                this->microIdx >= num_regs) {\n                                Vd_vu[i] = vcompress_buf[ei];\n                            }\n                        }\n                    ', 'OPMVV', 'SimdMiscOp'],{})


# VectorMaskFormat::vmandn_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) & !elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmand_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) & elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) | elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmxor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) ^ elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmorn_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) | !elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmnand_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            !(elem_mask(Vs2_vu, i) & elem_mask(Vs1_vu, i)));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmnor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            !(elem_mask(Vs2_vu, i) | elem_mask(Vs1_vu, i)));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmxnor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            !(elem_mask(Vs2_vu, i) ^ elem_mask(Vs1_vu, i)));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorIntFormat::vdivu_vv(['\n                        Vd_vu[i] = divu_vu(Vs2_vu[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


# VectorIntFormat::vdiv_vv(['\n                        Vd_vi[i] = div_vi(Vs2_vi[i], Vs1_vi[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


# VectorIntFormat::vremu_vv(['\n                        Vd_vu[i] = remu_vu(Vs2_vu[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


# VectorIntFormat::vrem_vv(['\n                        Vd_vi[i] = rem_vi(Vs2_vi[i], Vs1_vi[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


# VectorIntFormat::vmulhu_vv(['\n                        Vd_vu[i] = mulhu_vu(Vs2_vu[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vmul_vv(['\n                        Vd_vi[i] = Vs2_vi[i] * Vs1_vi[i];\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vmulhsu_vv(['\n                        Vd_vi[i] = mulhsu_vi(Vs2_vi[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vmulh_vv(['\n                        Vd_vi[i] = mulh_vi(Vs2_vi[i], Vs1_vi[i]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vmadd_vv(['\n                        Vd_vi[i] = Vs3_vi[i] * Vs1_vi[i] + Vs2_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntFormat::vnmsub_vv(['\n                        Vd_vi[i] = -(Vs3_vi[i] * Vs1_vi[i]) + Vs2_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntFormat::vmacc_vv(['\n                        Vd_vi[i] = Vs2_vi[i] * Vs1_vi[i] + Vs3_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntFormat::vnmsac_vv(['\n                        Vd_vi[i] = -(Vs2_vi[i] * Vs1_vi[i]) + Vs3_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwaddu_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset])\n                                + vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwadd_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                + vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsubu_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset])\n                                - vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsub_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                - vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwaddu_wv(['\n                        Vd_vwu[i] = Vs2_vwu[i] + vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwadd_wv(['\n                        Vd_vwi[i] = Vs2_vwi[i] + vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsubu_wv(['\n                        Vd_vwu[i] = Vs2_vwu[i] - vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsub_wv(['\n                        Vd_vwi[i] = Vs2_vwi[i] - vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwmulu_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset])\n                                * vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmulsu_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                * vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmul_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                * vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmaccu_vv(['\n                        Vd_vwu[i] = vwu(Vs1_vu[i + offset])\n                                * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwu[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmacc_vv(['\n                        Vd_vwi[i] = vwi(Vs1_vi[i + offset])\n                                * vwi(Vs2_vi[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmaccsu_vv(['\n                        Vd_vwi[i] = vwi(Vs1_vi[i + offset])\n                                * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vadd_vi(['\n                        Vd_vi[i] = Vs2_vi[i] + (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntFormat::vrsub_vi(['\n                        Vd_vi[i] = (vi)sext_5(SIMM5) - Vs2_vi[i];\n                    ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntFormat::vand_vi(['\n                        Vd_vi[i] = Vs2_vi[i] & (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAluOp'],{})


# VectorIntFormat::vor_vi(['\n                        Vd_vi[i] = Vs2_vi[i] | (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAluOp'],{})


# VectorIntFormat::vxor_vi(['\n                        Vd_vi[i] = Vs2_vi[i] ^ (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAluOp'],{})


# VectorGatherFormat::vrgather_vi((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        uint64_t zextImm = rvZext(SIMM5);\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint64_t idx = zextImm - vs2_elems * vs2_idx;\n                            if (zextImm >= vlmax)\n                                Vd_vu[i] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVI', 'SimdMiscOp'], {}))


# VectorSlideUpVIFormat::vslideup_vi((['\n                    int offset = (int)(uint64_t)(SIMM5);\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    RiscvISA::vreg_t old_vd;\n                    xc->getRegOperand(this, oldDstIdx, &old_vd);\n                    tmp_d0 = old_vd;\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVI', 'SimdMiscOp'], {}))


# VectorSlideDownVIFormat::vslidedown_vi((['\n                    int offset = (int)(uint64_t)(SIMM5);\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVI', 'SimdMiscOp'], {}))


# VectorIntFormat::vadc_vim(['\n                            Vd_vi[i] = Vs2_vi[i] +\n                                (vi)sext_5(SIMM5) + elem_mask(v0, ei);\n                        ', 'OPIVI', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vror_vi(['\n                        uint64_t shamt = SIMM5 | (BIT26 << 5);\n                        Vd_vu[i] =   (Vs2_vu[i] >> (shamt & (sew - 1)))\n                                   | (Vs2_vu[i] <<\n                                        ((sew - shamt) & (sew - 1)));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vmerge_vim(['\n                            Vd_vi[i] = elem_mask(v0, ei)\n                                    ? (vi)sext_5(SIMM5)\n                                    : Vs2_vi[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# VectorIntFormat::vmv_v_i(['\n                            Vd_vi[i] = (vi)sext_5(SIMM5);\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# VectorIntVxsatFormat::vsaddu_vi(['\n                        Vd_vu[i] = sat_addu_vu(Vs2_vu[i], (vu)sext_5(SIMM5),\n                            vxsatptr);\n                    ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsadd_vi(['\n                        Vd_vi[i] = sat_add_vi(Vs2_vi[i], (vi)sext_5(SIMM5),\n                            vxsatptr);\n                    ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntFormat::vsll_vi(['\n                        Vd_vu[i] = Vs2_vu[i] << ((vu)SIMM5 & (sew - 1) & 0x1f);\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vsrl_vi(['\n                        Vd_vu[i] = Vs2_vu[i] >> ((vu)SIMM5 & (sew - 1) & 0x1f);\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vssrl_vi(['\n                        int sh = SIMM5 & (vtype_SEW(vtype) - 1);\n                        __uint128_t res = Vs2_vu[i];\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , sh) >> sh;\n\n                        Vd_vu[i] = res;\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vsra_vi(['\n                        Vd_vi[i] = Vs2_vi[i] >> ((vu)SIMM5 & (sew - 1) & 0x1f);\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vssra_vi(['\n                        int sh = SIMM5 & (sew - 1);\n                        __int128_t val = Vs2_vi[i];\n\n                        val = int_rounding___int128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vi[i] = val >> sh;\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VMvWholeFormat::vmv1r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# VMvWholeFormat::vmv2r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# VMvWholeFormat::vmv4r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# VMvWholeFormat::vmv8r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmadc_vim(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], (vi)sext_5(SIMM5),\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmadc_vi(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], (vi)sext_5(SIMM5)));\n                        ', 'OPIVI', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmseq_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] == (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsne_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] != (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsleu_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] <= (vu)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsle_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] <= (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsgtu_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] > (vu)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsgt_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] > (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntNarrowingFormat::vnsrl_wi(['\n                        Vd_vu[i + offset] = (vu)(Vs2_vwu[i] >>\n                                            ((vwu)SIMM5 & (sew * 2 - 1)));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnsra_wi(['\n                        Vd_vi[i + offset] = (vi)(Vs2_vwi[i] >>\n                                            ((vwu)SIMM5 & (sew * 2 - 1)));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnclipu_wi(['\n                        vu max = std::numeric_limits_vu::max();\n                        uint64_t sign_mask =\n                            std::numeric_limits_uint64_t::max() << sew;\n                        __uint128_t res = Vs2_vwu[i];\n                        unsigned shift = VS1 & ((sew * 2) - 1);\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res & sign_mask) {\n                            // TODO: vxsat\n                            res = max;\n                        }\n\n                        Vd_vu[i + offset] = (vu)res;\n                    ', 'OPIVI', 'SimdCvtOp'],{})


# VectorIntNarrowingFormat::vnclip_wi(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        __int128_t res = Vs2_vwi[i];\n                        unsigned shift = VS1 & ((sew * 2) - 1);\n\n                        res = int_rounding___int128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res < min) {\n                            res = min;\n                            // TODO: vxsat\n                        } else if (res > max) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vi[i + offset] = (vi)res;\n                    ', 'OPIVI', 'SimdCvtOp'],{})


# VectorIntWideningFormat::vwsll_vi(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) <<\n                            (vwu(SIMM5) & ((vwu(sew) << 1) - 1));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vadd_vx(['\n                        Vd_vu[i] = Vs2_vu[i] + Rs1_vu;\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntFormat::vandn_vx(['\n                        Vd_vu[i] = Vs2_vu[i] & (~Rs1_vu);\n                    ', 'OPIVX', 'SimdAluOp'],{})


# VectorIntFormat::vsub_vx(['\n                        Vd_vu[i] = Vs2_vu[i] - Rs1_vu;\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntFormat::vrsub_vx(['\n                        Vd_vu[i] = Rs1_vu - Vs2_vu[i];\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntFormat::vminu_vx(['\n                        Vd_vu[i] = std::min(Vs2_vu[i], Rs1_vu);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntFormat::vmin_vx(['\n                        Vd_vi[i] = std::min(Vs2_vi[i], Rs1_vi);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntFormat::vmaxu_vx(['\n                        Vd_vu[i] = std::max(Vs2_vu[i], Rs1_vu);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntFormat::vmax_vx(['\n                        Vd_vi[i] = std::max(Vs2_vi[i], Rs1_vi);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntFormat::vand_vx(['\n                        Vd_vu[i] = Vs2_vu[i] & Rs1_vu;\n                    ', 'OPIVX', 'SimdAluOp'],{})


# VectorIntFormat::vor_vx(['\n                        Vd_vu[i] = Vs2_vu[i] | Rs1_vu;\n                    ', 'OPIVX', 'SimdAluOp'],{})


# VectorIntFormat::vxor_vx(['\n                        Vd_vu[i] = Vs2_vu[i] ^ Rs1_vu;\n                    ', 'OPIVX', 'SimdAluOp'],{})


# VectorSlideUpFormat::vslideup_vx((['\n                    int offset = (int)Rs1_vu;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorSlideDownFormat::vslidedown_vx((['\n                    int offset = (int)Rs1_vu;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorGatherFormat::vrgather_vx((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        uint64_t zextRs1 = rvZext(Rs1);\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint64_t idx = zextRs1 - vs2_elems * vs2_idx;\n                            if (zextRs1 >= vlmax)\n                                Vd_vu[i] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorIntFormat::vadc_vxm(['\n                            Vd_vi[i] = Vs2_vi[i] + Rs1_vi + elem_mask(v0, ei);\n                        ', 'OPIVX', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vsbc_vxm(['\n                            Vd_vi[i] = Vs2_vi[i] - Rs1_vi - elem_mask(v0, ei);\n                        ', 'OPIVX', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vror_vx(['\n                        Vd_vu[i] =   (Vs2_vu[i] >> (Rs1_vu & (sew - 1)))\n                                   | (Vs2_vu[i] <<\n                                        ((sew - Rs1_vu) & (sew - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vrol_vx(['\n                        Vd_vu[i] =   (Vs2_vu[i] << (Rs1_vu & (sew - 1)))\n                                   | (Vs2_vu[i] >>\n                                        ((sew - Rs1_vu) & (sew - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vmerge_vxm(['\n                            Vd_vu[i] = elem_mask(v0, ei) ? Rs1_vu : Vs2_vu[i];\n                        ', 'OPIVX', 'SimdMiscOp'],{})


# VectorIntFormat::vmv_v_x(['\n                                Vd_vu[i] = Rs1_vu;\n                            ', 'OPIVX', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntVxsatFormat::vsaddu_vx(['\n                        Vd_vu[i] = sat_addu_vu(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsadd_vx(['\n                        Vd_vu[i] = sat_add_vi(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vssubu_vx(['\n                        Vd_vu[i] = sat_subu_vu(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vssub_vx(['\n                        Vd_vu[i] = sat_sub_vi(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsmul_vx(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        bool overflow = Rs1_vi == Vs2_vi[i] && Rs1_vi == min;\n                        __int128_t result =\n                            (__int128_t)Rs1_vi * (__int128_t)Vs2_vi[i];\n                        result = int_rounding___uint128_t(\n                            result, 0 , sew - 1);\n                        result = result >> (sew - 1);\n                        if (overflow) {\n                            result = max;\n                            *vxsatptr = true;\n                        }\n\n                        Vd_vi[i] = (vi)result;\n                    ', 'OPIVX', 'SimdMultOp'],{})


# VectorIntFormat::vsll_vx(['\n                        Vd_vu[i] = Vs2_vu[i] << (Rs1_vu & (sew - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vsrl_vx(['\n                        Vd_vu[i] = Vs2_vu[i] >> (Rs1_vu & (sew - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vsra_vx(['\n                        Vd_vi[i] = Vs2_vi[i] >> (Rs1_vu & (sew - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vssrl_vx(['\n                        int sh = Rs1_vu & (sew - 1);\n                        __uint128_t val = Vs2_vu[i];\n\n                        val = int_rounding___uint128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vu[i] = val >> sh;\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vssra_vx(['\n                        int sh = Rs1_vu & (sew - 1);\n                        __int128_t val = Vs2_vi[i];\n\n                        val = int_rounding___int128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vi[i] = val >> sh;\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnsrl_wx(['\n                        Vd_vu[i + offset] = (vu)(Vs2_vwu[i] >>\n                                            ((vwu)Rs1_vu & (sew * 2 - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnsra_wx(['\n                        Vd_vi[i + offset] = (vi)(Vs2_vwi[i] >>\n                                            ((vwu)Rs1_vu & (sew * 2 - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnclipu_wx(['\n                        vu max = std::numeric_limits_vu::max();\n                        uint64_t sign_mask =\n                            std::numeric_limits_uint64_t::max() << sew;\n                        __uint128_t res = Vs2_vwu[i];\n                        unsigned shift = Rs1_vu & ((sew * 2) - 1);\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res & sign_mask) {\n                            // TODO: vxsat\n                            res = max;\n                        }\n\n                        Vd_vu[i + offset] = (vu)res;\n                    ', 'OPIVX', 'SimdCvtOp'],{})


# VectorIntNarrowingFormat::vnclip_wx(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        __int128_t res = Vs2_vwi[i];\n                        unsigned shift = Rs1_vi & ((sew * 2) - 1);\n\n                        res = int_rounding___int128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res < min) {\n                            res = min;\n                            // TODO: vxsat\n                        } else if (res > max) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vi[i + offset] = (vi)res;\n                    ', 'OPIVX', 'SimdCvtOp'],{})


# VectorIntMaskFormat::vmadc_vxm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], Rs1_vi,\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmadc_vx(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], Rs1_vi));\n                        ', 'OPIVX', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmsbc_vxm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Rs1_vi,\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmsbc_vx(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Rs1_vi));\n                        ', 'OPIVX', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmseq_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] == Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsne_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] != Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsltu_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] < Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmslt_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] < Rs1_vi));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsleu_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] <= Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsle_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] <= Rs1_vi));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsgtu_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] > Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsgt_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] > Rs1_vi));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntWideningFormat::vwsll_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) <<\n                            (vwu(Rs1_vu) & ((vwu(sew) << 1) - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatFormat::vfadd_vf(['\n                        auto fd = fadd_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatFormat::vfsub_vf(['\n                        auto fd = fsub_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatFormat::vfmin_vf(['\n                        auto fd = fmin_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatFormat::vfmax_vf(['\n                        auto fd = fmax_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                            Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatFormat::vfsgnj_vf(['\n                        Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                             ftype_freg_et(freg(Fs1_bits)),\n                                             false, false).v;\n                    ', 'OPFVF', 'SimdFloatExtOp'],{})


# VectorFloatFormat::vfsgnjn_vf(['\n                        Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                             ftype_freg_et(freg(Fs1_bits)),\n                                             true, false).v;\n                    ', 'OPFVF', 'SimdFloatExtOp'],{})


# VectorFloatFormat::vfsgnjx_vf(['\n                        Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                             ftype_freg_et(freg(Fs1_bits)),\n                                             false, true).v;\n                    ', 'OPFVF', 'SimdFloatExtOp'],{})


# VectorFloatSlideUpFormat::vfslide1up_vf((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                    if (vdIdx == 0) {\n                        if (this->vm || elem_mask(v0, 0)) {\n                            auto fd = ftype_freg_et(freg(Fs1_bits));\n                            Vd_vu[0] = fd.v;\n                        }\n                    }\n                ', 'OPFVF', 'SimdMiscOp'], {}))


# VectorFloatSlideDownFormat::vfslide1down_vf((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                    if (lastUop) {\n                        if (this->vm || elem_mask(v0,\n                            vdWindowLeft + microVl - 1)) {\n                            auto fd = ftype_freg_et(freg(Fs1_bits));\n                            Vd_vu[microVl - 1] = fd.v;\n                        }\n                    }\n                ', 'OPFVF', 'SimdMiscOp'], {}))


# VectorNonSplitFormat::vfmv_s_f((['\n                            if (this->vl) {\n                                auto fd = ftype_freg_et(freg(Fs1_bits));\n                                Vd_vu[0] = fd.v;\n                            }\n                        ', 'OPFVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorFloatFormat::vfmerge_vfm(['\n                            Vd_vu[i] = elem_mask(v0, ei)\n                                    ? ftype_freg_et(freg(Fs1_bits)).v\n                                    : Vs2_vu[i];\n                        ', 'OPFVF', 'SimdMiscOp'],{})


# VectorFloatFormat::vfmv_v_f(['\n                            auto fd = ftype_freg_et(freg(Fs1_bits));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVF', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatMaskFormat::vmfeq_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            feq_et(ftype_et(Vs2_vu[i]),\n                                    ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfle_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            fle_et(ftype_et(Vs2_vu[i]),\n                                    ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmflt_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            flt_et(ftype_et(Vs2_vu[i]),\n                                    ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfne_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            !feq_et(ftype_et(Vs2_vu[i]),\n                                     ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfgt_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            flt_et(ftype_freg_et(freg(Fs1_bits)),\n                                    ftype_et(Vs2_vu[i])));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfge_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            fle_et(ftype_freg_et(freg(Fs1_bits)),\n                                    ftype_et(Vs2_vu[i])));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatFormat::vfdiv_vf(['\n                        auto fd = fdiv_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatDivOp'],{})


# VectorFloatFormat::vfrdiv_vf(['\n                        auto fd = fdiv_et(ftype_freg_et(freg(Fs1_bits)),\n                                           ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatDivOp'],{})


# VectorFloatFormat::vfmul_vf(['\n                        auto fd = fmul_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultOp'],{})


# VectorFloatFormat::vfrsub_vf(['\n                        auto fd = fsub_et(ftype_freg_et(freg(Fs1_bits)),\n                                           ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatFormat::vfmadd_vf(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmadd_vf(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmsub_vf(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmsub_vf(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmacc_vf(['\n                        auto fd = fmadd_et(ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]),\n                                            ftype_et(Vs3_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmacc_vf(['\n                        auto fd = fmadd_et(\n                            fneg(ftype_freg_et(freg(Fs1_bits))),\n                            ftype_et(Vs2_vu[i]),\n                            fneg(ftype_et(Vs3_vu[i]))\n                        );\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmsac_vf(['\n                        auto fd = fmadd_et(ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]),\n                                            fneg(ftype_et(Vs3_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmsac_vf(['\n                        auto fd = fmadd_et(\n                            fneg(ftype_freg_et(freg(Fs1_bits))),\n                            ftype_et(Vs2_vu[i]),\n                            ftype_et(Vs3_vu[i])\n                        );\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwadd_vf(['\n                        auto fd = fadd_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwsub_vf(['\n                        auto fd = fsub_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwadd_wf(['\n                        auto fd = fadd_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwsub_wf(['\n                        auto fd = fsub_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwmul_vf(['\n                        auto fd = fmul_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultOp'],{})


# VectorFloatWideningFormat::vfwmacc_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_freg_et(freg(Fs1_bits))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwnmacc_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_freg_et(freg(Fs1_bits)))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwmsac_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_freg_et(freg(Fs1_bits))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwnmsac_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_freg_et(freg(Fs1_bits)))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vaaddu_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] + Rs1_vu;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntFormat::vaadd_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] + Rs1_vi;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntFormat::vclmul_vx(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Rs1_vu;\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 0; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 << j;\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vclmulh_vx(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Rs1_vu;\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 1; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 >> (64-j);\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorSlide1UpFormat::vslide1up_vx((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                    if (vdIdx == 0) {\n                        if (this->vm || elem_mask(v0, 0)) {\n                            Vd_vu[0] = Rs1_vu;\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorSlide1DownFormat::vslide1down_vx((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                    if (lastUop) {\n                        if (this->vm || elem_mask(v0,\n                            vdWindowLeft + microVl - 1)) {\n                            Vd_vu[microVl - 1] = Rs1_vu;\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorNonSplitFormat::vmv_s_x((['\n                            if (this->vl) {\n                                Vd_vu[0] = Rs1_vu;\n                            }\n                        ', 'OPMVX', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntFormat::vasubu_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] - Rs1_vu;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntFormat::vasub_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] - Rs1_vi;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntFormat::vdivu_vx(['\n                        Vd_vu[i] = divu_vu(Vs2_vu[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdDivOp'],{})


# VectorIntFormat::vdiv_vx(['\n                        Vd_vi[i] = div_vi(Vs2_vi[i], Rs1_vi);\n                    ', 'OPMVX', 'SimdDivOp'],{})


# VectorIntFormat::vremu_vx(['\n                        Vd_vu[i] = remu_vu(Vs2_vu[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdDivOp'],{})


# VectorIntFormat::vrem_vx(['\n                        Vd_vi[i] = rem_vi(Vs2_vi[i], Rs1_vi);\n                    ', 'OPMVX', 'SimdDivOp'],{})


# VectorIntFormat::vmulhu_vx(['\n                        Vd_vu[i] = mulhu_vu(Vs2_vu[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vmul_vx(['\n                        Vd_vi[i] = Vs2_vi[i] * Rs1_vi;\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vmulhsu_vx(['\n                        Vd_vi[i] = mulhsu_vi(Vs2_vi[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vmulh_vx(['\n                        Vd_vi[i] = mulh_vi(Vs2_vi[i], Rs1_vi);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vmadd_vx(['\n                        Vd_vi[i] = Vs3_vi[i] * Rs1_vi + Vs2_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntFormat::vnmsub_vx(['\n                        Vd_vi[i] = -(Vs3_vi[i] * Rs1_vi) + Vs2_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntFormat::vmacc_vx(['\n                        Vd_vi[i] = Vs2_vi[i] * Rs1_vi + Vs3_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntFormat::vnmsac_vx(['\n                        Vd_vi[i] = -(Vs2_vi[i] * Rs1_vi) + Vs3_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwaddu_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) + vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwadd_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) + vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsubu_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) - vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsub_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) - vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwaddu_wx(['\n                        Vd_vwu[i] = Vs2_vwu[i] + vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwadd_wx(['\n                        Vd_vwi[i] = Vs2_vwi[i] + vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsubu_wx(['\n                        Vd_vwu[i] = Vs2_vwu[i] - vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsub_wx(['\n                        Vd_vwi[i] = Vs2_vwi[i] - vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwmulu_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) * vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmulsu_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) * vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmul_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) * vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmaccu_vx(['\n                        Vd_vwu[i] = vwu(Rs1_vu) * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwu[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmacc_vx(['\n                        Vd_vwi[i] = vwi(Rs1_vi) * vwi(Vs2_vi[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmaccus_vx(['\n                        Vd_vwi[i] = vwu(Rs1_vu) * vwi(Vs2_vi[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmaccsu_vx(['\n                        Vd_vwi[i] = vwi(Rs1_vi) * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# Unknown::unknown(([], {}))

# VConfOp::vsetvli(['\n                        uint64_t rd_bits = RD;\n                        uint64_t rs1_bits = RS1;\n                        uint64_t requested_vl = Rs1_ud;\n                        uint64_t requested_vtype = zimm11;\n                        uint32_t vlmax = getVlmax(Vtype, vlen);\n                        uint32_t current_vl = VL;\n                    ', '\n                        Rd_ud = new_vl;\n                        VL = new_vl;\n                        Vtype = new_vtype;\n                        IsVset = true;\n                    ', 'VSetVlDeclare', 'VSetVliBranchTarget', 'SimdConfigOp', 'IsUncondControl', 'IsIndirectControl'],{})

# CPP: Vsetvli::Vsetvli(ExtMachInst _mach_inst, uint32_t _elen,
# CPP:                                uint32_t _vlen)
# CPP: : VConfOp("vsetvli", _mach_inst, _elen, _vlen, SimdConfigOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 1
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:     self.flags["IsControl"] = True
# CPP:     self.flags["IsIndirectControl"] = True
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsUncondControl"] = True
# CPP:     }

# VConfOp::vsetvl(['\n                            uint64_t rd_bits = RD;\n                            uint64_t rs1_bits = RS1;\n                            uint64_t requested_vl = Rs1_ud;\n                            uint64_t requested_vtype = Rs2_ud;\n                            uint32_t vlmax = getVlmax(Vtype, vlen);\n                            uint32_t current_vl = VL;\n                        ', '\n                            Rd_ud = new_vl;\n                            VL = new_vl;\n                            Vtype = new_vtype;\n                            IsVset = true;\n                        ', 'VSetVlDeclare', 'VSetVlBranchTarget', 'SimdConfigOp', 'IsUncondControl', 'IsIndirectControl'],{})

# CPP: Vsetvl::Vsetvl(ExtMachInst _mach_inst, uint32_t _elen,
# CPP:                                uint32_t _vlen)
# CPP: : VConfOp("vsetvl", _mach_inst, _elen, _vlen, SimdConfigOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 2
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:         self._src_regs.append(((RS1) == 0) ? RegId() : intRegClass[RS1])
# CPP:         self._src_regs.append(((RS2) == 0) ? RegId() : intRegClass[RS2])
# CPP:     self.flags["IsControl"] = True
# CPP:     self.flags["IsIndirectControl"] = True
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsUncondControl"] = True
# CPP:     }

# VConfOp::vsetivli(['\n                            uint64_t rd_bits = RD;\n                            uint64_t rs1_bits = -1;\n                            uint64_t requested_vl = uimm;\n                            uint64_t requested_vtype = zimm10;\n                            uint32_t vlmax = getVlmax(Vtype, vlen);\n                            uint32_t current_vl = VL;\n                        ', '\n                            Rd_ud = new_vl;\n                            VL = new_vl;\n                            Vtype = new_vtype;\n                            IsVset = true;\n                        ', 'VSetiVliDeclare', 'VSetiVliBranchTarget', 'SimdConfigOp', 'IsUncondControl', 'IsDirectControl'],{})

# CPP: Vsetivli::Vsetivli(ExtMachInst _mach_inst, uint32_t _elen,
# CPP:                                uint32_t _vlen)
# CPP: : VConfOp("vsetivli", _mach_inst, _elen, _vlen, SimdConfigOp)
# CPP:     {

# CPP:     self._src_regs = [None] * 0
# CPP:     self._dest_regs = [None] * 1

# CPP:         self._dest_regs.append(((RD) == 0) ? RegId() : intRegClass[RD])
# CPP:     self.flags["IsControl"] = True
# CPP:     self.flags["IsDirectControl"] = True
# CPP:     self.flags["IsInteger"] = True
# CPP:     self.flags["IsUncondControl"] = True
# CPP:     }

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# BOp::beq(['\n                    if (rvSext(Rs1) == rvSext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})

# BOp::bne(['\n                    if (rvSext(Rs1) != rvSext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})

# BOp::blt(['\n                    if (rvSext(Rs1_sd) < rvSext(Rs2_sd)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})

# BOp::bge(['\n                    if (rvSext(Rs1_sd) >= rvSext(Rs2_sd)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})

# BOp::bltu(['\n                    if (rvZext(Rs1) < rvZext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})

# BOp::bgeu(['\n                    if (rvZext(Rs1) >= rvZext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})

# Unknown::unknown(([], {}))

# Jump::jalr((['\n                Rd = rvSext(NPC);\n                NPC = rvSext((imm + Rs1) & (~0x1));\n            ', 'IsIndirectControl', 'IsUncondControl'], {}))

# Unknown::unknown(([], {}))

# JOp::jal((['\n            Rd = rvSext(NPC);\n            NPC = rvSext(PC + imm);\n        ', 'IsDirectControl', 'IsUncondControl'], {}))


# SystemOp::ebreak(['\n                            return executeEBreakOrSemihosting(xc);\n                        ', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})

# Unknown::unknown(([], {}))


# Unknown::unknown(([], {}))


# SystemOp::sinval_vvma(['\n                        warn("sinval_vvma not implemented");\n                    ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})

# SystemOp::sfence_w_inval(['\n                            warn("sfence_w_inval not implemented");\n                        ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})

# SystemOp::sfence_inval_ir(['\n                            warn("sfence_inval_ir not implemented");\n                        ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})

# Unknown::unknown(([], {}))


# SystemOp::hinval_vvma(['\n                        warn("hinval_vvma not implemented");\n                    ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})


# Unknown::unknown(([], {}))

# SystemOp::hinval_gvma(['\n                            warn("hinval_gvma unimplemented");\n                        ', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# CSROp::csrrw(['\n                    Rd = rvSext(data);\n                    data = rvZext(Rs1);\n                ', 'RD != 0', 'true', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})

# CSROp::csrrs(['\n                    Rd = rvSext(data);\n                    data = rvZext(data | Rs1);\n                ', 'true', 'RS1 != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})

# CSROp::csrrc(['\n                    Rd = rvSext(data);\n                    data = rvZext(data & ~Rs1);\n                ', 'true', 'RS1 != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})

# CSROp::csrrwi(['\n                    Rd = rvSext(data);\n                    data = rvZext(uimm);\n                ', 'RD != 0', 'true', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})

# CSROp::csrrsi(['\n                    Rd = rvSext(data);\n                    data = rvZext(data | uimm);\n                ', 'true', 'uimm != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})

# CSROp::csrrci(['\n                    Rd = rvSext(data);\n                    data = rvZext(data & ~uimm);\n                ', 'true', 'uimm != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})

# HyperLoad::hlv_b((['\n                        Rd_sd = Mem_sb;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))

# HyperLoad::hlv_bu((['\n                        Rd = Mem_ub;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))

# Unknown::unknown(([], {}))

# HyperStore::hsv_b((['\n                    Mem_ub = Rs2_ub;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))

# HyperLoad::hlv_h((['\n                        Rd_sd = Mem_sh;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))

# HyperLoad::hlv_hu((['\n                        Rd = Mem_uh;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))

# HyperLoad::hlvx_hu((['\n                        Rd = Mem_uh;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT', 'ARCH_BITS & XlateFlags::HLVX']}))

# Unknown::unknown(([], {}))

# HyperStore::hsv_h((['\n                        Mem_uh = Rs2_uh\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))

# HyperLoad::hlv_w((['\n                        Rd_sd = Mem_sw;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))

# HyperLoad::hlv_wu((['\n                        Rd = Mem_uw;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))

# HyperLoad::hlvx_wu((['\n                        Rd = Mem_uw;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT', 'ARCH_BITS & XlateFlags::HLVX']}))

# Unknown::unknown(([], {}))

# HyperStore::hsv_w((['\n                    Mem_uw = Rs2_uw;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))

# HyperLoad::hlv_d((['\n                    Rd_sd = Mem_sd;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))

# HyperStore::hsv_d((['\n                    Mem_ud = Rs2_ud;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# M5Op::M5Op(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))
