# DO NOT EDIT
# This file was automatically generated from an ISA description:
#   riscv/isa/main.isa

from pyisa.riscv.runtime import (
    RiscvISA,
    Instruction, bits, sext, rvSext, rvSelect,
    signed_byte, signed_half, signed_word, signed_dword,
    StackPointerReg, ReturnAddrReg,
    IllegalInstFault, NoFault,
    updateFPUStatus,
    VTYPE, get_vflmul, get_sew, get_sew_from_vtype, get_vlmax, get_new_vtype, get_new_vl,
    elem_mask, read_vec_element, write_vec_element,
    bits_to_float, float_to_bits,
    bits_to_float32, float32_to_bits, bits_to_float64, float64_to_bits,
    bits_to_float16, float16_to_bits,
    # Bit manipulation functions (Zbb)
    clz32, clz64, ctz32, ctz64, popCount,
    # Division/remainder functions (M extension)
    div, divu, rem, remu,
    # Crypto functions (Zkn, Zks)
    _rvk_emu_zip_32, _rvk_emu_unzip_32,
    _rvk_emu_sha256sum0, _rvk_emu_sha256sum1,
    _rvk_emu_sha256sig0, _rvk_emu_sha256sig1,
    _rvk_emu_sha512sum0, _rvk_emu_sha512sum1,
    _rvk_emu_sha512sig0, _rvk_emu_sha512sig1,
    _rvk_emu_sha512sum0r, _rvk_emu_sha512sum1r,
    _rvk_emu_sha512sig0l, _rvk_emu_sha512sig1l,
    _rvk_emu_sha512sig0h, _rvk_emu_sha512sig1h,
    _rvk_emu_sm3p0, _rvk_emu_sm3p1,
    _rvk_emu_sm4ed, _rvk_emu_sm4ks,
    _rvk_emu_aes64im, _rvk_emu_aes64ks1i, _rvk_emu_aes64ks2,
    _rvk_emu_aes64es, _rvk_emu_aes64esm,
    _rvk_emu_aes64ds, _rvk_emu_aes64dsm,
    _rvk_emu_aes32esi, _rvk_emu_aes32esmi,
    _rvk_emu_aes32dsi, _rvk_emu_aes32dsmi,
    _rvk_emu_grev_32, _rvk_emu_grev_64,
    _rvk_emu_brev8_32, _rvk_emu_brev8_64,
    _rvk_emu_xperm4_32, _rvk_emu_xperm4_64,
    _rvk_emu_xperm8_32, _rvk_emu_xperm8_64,
)
from pyisa.riscv.phase_dataclasses import (
    IntAluRRResult, IntAluRIResult, LuiAuipcResult, IntAluCmMVSAResult,
    LsuEaResult, LsuStoreComputeResult, LsuIntLoadResult, LsuIntStoreResult,
    LsuFloatLoadResult, LsuFloatStoreResult, LsuAtomicResult,
    LsuLrScResult, LsuCboResult, LsuPrefetchResult, LsuCmPushPopRetResult,
    FpuRRResult, FpuRIResult, FpuFMAResult, FpuCompareResult,
    FpuFloatToIntResult, FpuIntToFloatResult, FpuFmvpDxResult,
    FpuFcvtLdResult, FpuFliResult,
    BranchResult, JumpJalResult, JumpJalrResult,
    JumpCJResult, JumpCJRResult, JumpCmJaltResult,
    CsrResult, SystemPrivResult, SystemFenceResult,
    SystemFenceIResult, SystemVsetvlResult,
    VecAluVVResult, VecAluVXResult,
)

def RVTYPE(machInst):
    return getattr(machInst, 'rv_type')

def ENABLE_ZCD(machInst):
    return getattr(machInst, 'enable_zcd')

def QUADRANT(machInst):
    return bits(machInst, 1, 0)

def OPCODE5(machInst):
    return bits(machInst, 6, 2)

def ALL(machInst):
    return bits(machInst, 31, 0)

def RD(machInst):
    return bits(machInst, 11, 7)

def FUNCT3(machInst):
    return bits(machInst, 14, 12)

def RS1(machInst):
    return bits(machInst, 19, 15)

def RS2(machInst):
    return bits(machInst, 24, 20)

def FUNCT7(machInst):
    return bits(machInst, 31, 25)

def SRTYPE(machInst):
    return bits(machInst, 30, 30)

def SHAMT5(machInst):
    return bits(machInst, 24, 20)

def SHAMT6(machInst):
    return bits(machInst, 25, 20)

def SHAMT6BIT5(machInst):
    return bits(machInst, 25, 25)

def IMM12(machInst):
    return bits(machInst, 31, 20)

def SUCC(machInst):
    return bits(machInst, 23, 20)

def PRED(machInst):
    return bits(machInst, 27, 24)

def IMM5(machInst):
    return bits(machInst, 11, 7)

def IMM7(machInst):
    return bits(machInst, 31, 25)

def IMM20(machInst):
    return bits(machInst, 31, 12)

def BIMM12BIT11(machInst):
    return bits(machInst, 7, 7)

def BIMM12BITS4TO1(machInst):
    return bits(machInst, 11, 8)

def BIMM12BITS10TO5(machInst):
    return bits(machInst, 30, 25)

def IMMSIGN(machInst):
    return bits(machInst, 31, 31)

def UJIMMBITS10TO1(machInst):
    return bits(machInst, 30, 21)

def UJIMMBIT11(machInst):
    return bits(machInst, 20, 20)

def UJIMMBITS19TO12(machInst):
    return bits(machInst, 19, 12)

def FUNCT12(machInst):
    return bits(machInst, 31, 20)

def CSRIMM(machInst):
    return bits(machInst, 19, 15)

def FD(machInst):
    return bits(machInst, 11, 7)

def FS1(machInst):
    return bits(machInst, 19, 15)

def FS2(machInst):
    return bits(machInst, 24, 20)

def FS3(machInst):
    return bits(machInst, 31, 27)

def ROUND_MODE(machInst):
    return bits(machInst, 14, 12)

def CONV_SGN(machInst):
    return bits(machInst, 24, 20)

def FUNCT2(machInst):
    return bits(machInst, 26, 25)

def AMOFUNCT(machInst):
    return bits(machInst, 31, 27)

def AQ(machInst):
    return bits(machInst, 26, 26)

def RL(machInst):
    return bits(machInst, 25, 25)

def COPCODE(machInst):
    return bits(machInst, 15, 13)

def CFUNCT6LOW3(machInst):
    return bits(machInst, 12, 10)

def CFUNCT1(machInst):
    return bits(machInst, 12, 12)

def CFUNCT1BIT6(machInst):
    return bits(machInst, 6, 6)

def CFUNCT2HIGH(machInst):
    return bits(machInst, 11, 10)

def CFUNCT2LOW(machInst):
    return bits(machInst, 6, 5)

def CFUNCT2MID(machInst):
    return bits(machInst, 9, 8)

def JTINDEX5TO7(machInst):
    return bits(machInst, 9, 7)

def JTINDEX(machInst):
    return bits(machInst, 9, 2)

def RC1(machInst):
    return bits(machInst, 11, 7)

def RC2(machInst):
    return bits(machInst, 6, 2)

def RP1(machInst):
    return bits(machInst, 9, 7)

def RP2(machInst):
    return bits(machInst, 4, 2)

def R1S(machInst):
    return bits(machInst, 9, 7)

def R2S(machInst):
    return bits(machInst, 4, 2)

def FC1(machInst):
    return bits(machInst, 11, 7)

def FC2(machInst):
    return bits(machInst, 6, 2)

def FP2(machInst):
    return bits(machInst, 4, 2)

def CJUMPIMM(machInst):
    return bits(machInst, 12, 2)

def CJUMPIMM3TO1(machInst):
    return bits(machInst, 5, 3)

def CJUMPIMM4TO4(machInst):
    return bits(machInst, 11, 11)

def CJUMPIMM5TO5(machInst):
    return bits(machInst, 2, 2)

def CJUMPIMM6TO6(machInst):
    return bits(machInst, 7, 7)

def CJUMPIMM7TO7(machInst):
    return bits(machInst, 6, 6)

def CJUMPIMM9TO8(machInst):
    return bits(machInst, 10, 9)

def CJUMPIMM10TO10(machInst):
    return bits(machInst, 8, 8)

def CJUMPIMMSIGN(machInst):
    return bits(machInst, 12, 12)

def CIMM8(machInst):
    return bits(machInst, 12, 5)

def CIMM6(machInst):
    return bits(machInst, 12, 7)

def CIMM5(machInst):
    return bits(machInst, 6, 2)

def CIMM3(machInst):
    return bits(machInst, 12, 10)

def CIMM2(machInst):
    return bits(machInst, 6, 5)

def CIMM1(machInst):
    return bits(machInst, 12, 12)

def M5FUNC(machInst):
    return bits(machInst, 31, 25)

def BIT24(machInst):
    return bits(machInst, 24, 24)

def BIT25(machInst):
    return bits(machInst, 25, 25)

def RNUM(machInst):
    return bits(machInst, 23, 20)

def KFUNCT5(machInst):
    return bits(machInst, 29, 25)

def BS(machInst):
    return bits(machInst, 31, 30)

def VFUNCT6(machInst):
    return bits(machInst, 31, 26)

def VFUNCT5(machInst):
    return bits(machInst, 30, 26)

def VFUNCT3(machInst):
    return bits(machInst, 14, 12)

def VFUNCT2(machInst):
    return bits(machInst, 30, 29)

def VS3(machInst):
    return bits(machInst, 11, 7)

def VS2(machInst):
    return bits(machInst, 24, 20)

def VS1(machInst):
    return bits(machInst, 19, 15)

def VD(machInst):
    return bits(machInst, 11, 7)

def NF(machInst):
    return bits(machInst, 31, 29)

def MEW(machInst):
    return bits(machInst, 28, 28)

def MOP(machInst):
    return bits(machInst, 27, 26)

def VM(machInst):
    return bits(machInst, 25, 25)

def LUMOP(machInst):
    return bits(machInst, 24, 20)

def SUMOP(machInst):
    return bits(machInst, 24, 20)

def WIDTH(machInst):
    return bits(machInst, 14, 12)

def BIT31(machInst):
    return bits(machInst, 31, 31)

def BIT30(machInst):
    return bits(machInst, 30, 30)

def SIMM5(machInst):
    return bits(machInst, 19, 15)

def SIMM3(machInst):
    return bits(machInst, 12, 10)

def ZIMM_VSETVLI(machInst):
    return bits(machInst, 30, 20)

def ZIMM_VSETIVLI(machInst):
    return bits(machInst, 29, 20)

def UIMM_VSETIVLI(machInst):
    return bits(machInst, 19, 15)

def BIT26(machInst):
    return bits(machInst, 26, 26)


class C_addi4spn(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['StackPointerReg']
    destRegSpecs = ['RP2 + 8']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('c_addi4spn', machInst)
        imm = 0

        imm = bits(CIMM8(self.machInst), 1, 1) << 2 | bits(CIMM8(self.machInst), 0, 0) << 3 | bits(CIMM8(self.machInst), 7, 6) << 4 | bits(CIMM8(self.machInst), 5, 2) << 6

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        sp = xc.get_int_reg(StackPointerReg(self.machInst))

        # Execute

        if imm == 0:
            raise IllegalInstFault("immediate = 0", self.machInst)
        Rp2 = rvSext(sp + imm)

        # Write destination operands
        xc.set_int_reg(RP2(self.machInst) + 8, Rp2)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        sp = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if imm == 0:
            raise IllegalInstFault("immediate = 0", self.machInst)
        Rp2 = rvSext(sp + imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rp2)


class C_fld(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'FloatMemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['FP2 + 8']
    # Instruction category
    category = 'LSU_FLOAT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('c_fld', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = CIMM3(self.machInst) << 3 | CIMM2(self.machInst) << 6

        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)


        EA = rvSext(Rp1 + offset)

        Mem = xc.mem_read(EA, 8)

        Fp2_bits = Mem & 0xFFFFFFFFFFFFFFFF

        xc.set_float_reg(FP2(self.machInst) + 8, Fp2_bits)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rp1 = operands.src_val_0

        EA = 0

        offset = CIMM3(self.machInst) << 3 | CIMM2(self.machInst) << 6


        EA = rvSext(Rp1 + offset)

        result = LsuEaResult(eff_addr=EA)
        return result


class C_lw(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['RP2 + 8']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 4

    def __init__(self, machInst):
        super().__init__('c_lw', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = (bits(CIMM2(self.machInst), 1, 1) << 2 |
                 CIMM3(self.machInst) << 3 |
                 bits(CIMM2(self.machInst), 0, 0) << 6)

        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)


        EA = rvSext(Rp1 + offset)

        Mem = xc.mem_read(EA, 4)

        Rp2 = Mem

        xc.set_int_reg(RP2(self.machInst) + 8, Rp2 & 0xFFFFFFFFFFFFFFFF)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rp1 = operands.src_val_0

        EA = 0

        offset = (bits(CIMM2(self.machInst), 1, 1) << 2 |
                 CIMM3(self.machInst) << 3 |
                 bits(CIMM2(self.machInst), 0, 0) << 6)


        EA = rvSext(Rp1 + offset)

        result = LsuEaResult(eff_addr=EA)
        return result


class C_flw(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'FloatMemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['FP2 + 8']
    # Instruction category
    category = 'LSU_FLOAT_LOAD'
    # Memory access size (bytes)
    mem_size = 4

    def __init__(self, machInst):
        super().__init__('c_flw', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = (bits(CIMM2(self.machInst), 1, 1) << 2 |
                 CIMM3(self.machInst) << 3 |
                 bits(CIMM2(self.machInst), 0, 0) << 6)

        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)


        EA = rvSext(Rp1 + offset)

        Mem = xc.mem_read(EA, 4)

        Fp2_bits = Mem & 0xFFFFFFFF

        xc.set_float_reg(FP2(self.machInst) + 8, Fp2_bits)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rp1 = operands.src_val_0

        EA = 0

        offset = (bits(CIMM2(self.machInst), 1, 1) << 2 |
                 CIMM3(self.machInst) << 3 |
                 bits(CIMM2(self.machInst), 0, 0) << 6)


        EA = rvSext(Rp1 + offset)

        result = LsuEaResult(eff_addr=EA)
        return result


class C_ld(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['RP2 + 8']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('c_ld', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = CIMM3(self.machInst) << 3 | CIMM2(self.machInst) << 6

        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)


        EA = Rp1 + offset

        Mem = xc.mem_read(EA, 8)

        Rp2 = Mem

        xc.set_int_reg(RP2(self.machInst) + 8, Rp2 & 0xFFFFFFFFFFFFFFFF)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rp1 = operands.src_val_0

        EA = 0

        offset = CIMM3(self.machInst) << 3 | CIMM2(self.machInst) << 6


        EA = Rp1 + offset

        result = LsuEaResult(eff_addr=EA)
        return result


class C_lbu(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['RP2 + 8']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 1

    def __init__(self, machInst):
        super().__init__('c_lbu', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = (bits(CIMM2(self.machInst), 0, 0) << 1) | bits(CIMM2(self.machInst), 1, 1)

        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)


        EA = rvSext(Rp1 + offset)

        Mem = xc.mem_read(EA, 1)

        Rp2 = Mem

        xc.set_int_reg(RP2(self.machInst) + 8, Rp2)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rp1 = operands.src_val_0

        EA = 0

        offset = (bits(CIMM2(self.machInst), 0, 0) << 1) | bits(CIMM2(self.machInst), 1, 1)


        EA = rvSext(Rp1 + offset)

        result = LsuEaResult(eff_addr=EA)
        return result


class C_lhu(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['RP2 + 8']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 2

    def __init__(self, machInst):
        super().__init__('c_lhu', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = bits(CIMM2(self.machInst), 0, 0) << 1

        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)


        EA = rvSext(Rp1 + offset)

        Mem = xc.mem_read(EA, 2)

        Rp2 = Mem

        xc.set_int_reg(RP2(self.machInst) + 8, Rp2)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rp1 = operands.src_val_0

        EA = 0

        offset = bits(CIMM2(self.machInst), 0, 0) << 1


        EA = rvSext(Rp1 + offset)

        result = LsuEaResult(eff_addr=EA)
        return result


class C_lh(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['RP2 + 8']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 2

    def __init__(self, machInst):
        super().__init__('c_lh', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = bits(CIMM2(self.machInst), 0, 0) << 1

        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)


        EA = rvSext(Rp1 + offset)

        Mem = xc.mem_read(EA, 2)

        Rp2 = Mem

        xc.set_int_reg(RP2(self.machInst) + 8, Rp2 & 0xFFFFFFFFFFFFFFFF)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rp1 = operands.src_val_0

        EA = 0

        offset = bits(CIMM2(self.machInst), 0, 0) << 1


        EA = rvSext(Rp1 + offset)

        result = LsuEaResult(eff_addr=EA)
        return result


class C_sb(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RP1 + 8', 'RP2 + 8']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('c_sb', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = (bits(CIMM2(self.machInst), 0, 0) << 1) | bits(CIMM2(self.machInst), 1, 1)

        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)
        Rp2 = xc.get_int_reg(RP2(self.machInst) + 8)


        EA = rvSext(Rp1 + offset)


        Mem = Rp2

        xc.mem_write(EA, 1, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rp1 = operands.src_val_0
        Rp2 = operands.src_val_1

        EA = 0

        offset = (bits(CIMM2(self.machInst), 0, 0) << 1) | bits(CIMM2(self.machInst), 1, 1)


        EA = rvSext(Rp1 + offset)

        store_data = Rp2
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class C_sh(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RP1 + 8', 'RP2 + 8']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('c_sh', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = (bits(CIMM2(self.machInst), 0, 0) << 1)

        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)
        Rp2 = xc.get_int_reg(RP2(self.machInst) + 8)


        EA = rvSext(Rp1 + offset)


        Mem = Rp2

        xc.mem_write(EA, 2, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rp1 = operands.src_val_0
        Rp2 = operands.src_val_1

        EA = 0

        offset = (bits(CIMM2(self.machInst), 0, 0) << 1)


        EA = rvSext(Rp1 + offset)

        store_data = Rp2
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class C_fsd(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'FloatMemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RP1 + 8', 'FP2 + 8']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_FLOAT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('c_fsd', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = CIMM3(self.machInst) << 3 | CIMM2(self.machInst) << 6

        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)
        Fp2_bits = xc.get_float_reg(FP2(self.machInst) + 8)


        EA = rvSext(Rp1 + offset)


        Mem = Fp2_bits & 0xFFFFFFFFFFFFFFFF

        xc.mem_write(EA, 8, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rp1 = operands.src_val_0
        Fp2_bits = operands.src_val_1

        EA = 0

        offset = CIMM3(self.machInst) << 3 | CIMM2(self.machInst) << 6


        EA = rvSext(Rp1 + offset)

        store_data = Fp2_bits & 0xFFFFFFFFFFFFFFFF
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class C_sw(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RP1 + 8', 'RP2 + 8']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('c_sw', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = (bits(CIMM2(self.machInst), 1, 1) << 2 |
                 CIMM3(self.machInst) << 3 |
                 bits(CIMM2(self.machInst), 0, 0) << 6)

        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)
        Rp2 = xc.get_int_reg(RP2(self.machInst) + 8)


        EA = rvSext(Rp1 + offset)


        Mem = Rp2

        xc.mem_write(EA, 4, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rp1 = operands.src_val_0
        Rp2 = operands.src_val_1

        EA = 0

        offset = (bits(CIMM2(self.machInst), 1, 1) << 2 |
                 CIMM3(self.machInst) << 3 |
                 bits(CIMM2(self.machInst), 0, 0) << 6)


        EA = rvSext(Rp1 + offset)

        store_data = Rp2
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class C_fsw(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'FloatMemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RP1 + 8', 'FP2 + 8']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_FLOAT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('c_fsw', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = (bits(CIMM2(self.machInst), 1, 1) << 2 |
                 CIMM3(self.machInst) << 3 |
                 bits(CIMM2(self.machInst), 0, 0) << 6)

        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)
        Fp2_bits = xc.get_float_reg(FP2(self.machInst) + 8)


        EA = rvSext(Rp1 + offset)


        Mem = Fp2_bits & 0xFFFFFFFF

        xc.mem_write(EA, 4, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rp1 = operands.src_val_0
        Fp2_bits = operands.src_val_1

        EA = 0

        offset = (bits(CIMM2(self.machInst), 1, 1) << 2 |
                 CIMM3(self.machInst) << 3 |
                 bits(CIMM2(self.machInst), 0, 0) << 6)


        EA = rvSext(Rp1 + offset)

        store_data = Fp2_bits & 0xFFFFFFFF
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class C_sd(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RP1 + 8', 'RP2 + 8']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('c_sd', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = CIMM3(self.machInst) << 3 | CIMM2(self.machInst) << 6

        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)
        Rp2 = xc.get_int_reg(RP2(self.machInst) + 8)


        EA = Rp1 + offset


        Mem = Rp2

        xc.mem_write(EA, 8, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rp1 = operands.src_val_0
        Rp2 = operands.src_val_1

        EA = 0

        offset = CIMM3(self.machInst) << 3 | CIMM2(self.machInst) << 6


        EA = Rp1 + offset

        store_data = Rp2
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class C_addi(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RC1']
    destRegSpecs = ['RC1']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('c_addi', machInst)
        imm = 0

        imm = sext(CIMM5(self.machInst) | (CIMM1(self.machInst) << 5), 6)

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rc1 = signed_dword(xc.get_int_reg(RC1(self.machInst)))

        # Execute

        if (RC1(self.machInst) == 0) != (imm == 0):
            if RC1(self.machInst) == 0:
                pass  # imm != 0 is HINT
            else:
                pass  # imm == 0 is HINT
        Rc1 = rvSext(Rc1 + imm)

        # Write destination operands
        xc.set_int_reg(RC1(self.machInst), Rc1 & 0xFFFFFFFFFFFFFFFF)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rc1 = signed_dword(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        if (RC1(self.machInst) == 0) != (imm == 0):
            if RC1(self.machInst) == 0:
                pass  # imm != 0 is HINT
            else:
                pass  # imm == 0 is HINT
        Rc1 = rvSext(Rc1 + imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rc1 & 0xFFFFFFFFFFFFFFFF)


class C_jal(Instruction):
    # Instruction flags
    IsCall = True
    IsControl = True
    IsDirectControl = True
    IsInteger = True
    IsUncondControl = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['ReturnAddrReg']
    # Instruction category
    category = 'JUMP_JAL'

    def __init__(self, machInst):
        super().__init__('c_jal', machInst)
        imm = 0

        imm = sext(((CJUMPIMM3TO1(self.machInst) << 1) |
                    (CJUMPIMM4TO4(self.machInst) << 4) |
                    (CJUMPIMM5TO5(self.machInst) << 5) |
                    (CJUMPIMM6TO6(self.machInst) << 6) |
                    (CJUMPIMM7TO7(self.machInst) << 7) |
                    (CJUMPIMM9TO8(self.machInst) << 8) |
                    (CJUMPIMM10TO10(self.machInst) << 10) |
                    (CJUMPIMMSIGN(self.machInst) << 11)), 12)

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        PC = xc.get_pc()
        NPC = xc.get_npc()

        # Execute

        ra = rvSext(NPC)
        NPC = rvSext(PC + imm)

        # Write destination operands
        xc.set_int_reg(ReturnAddrReg(self.machInst), ra)
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        PC = operands.pc_val
        NPC = operands.npc_val

        # Execute (using phased_code with xc refs replaced)

        ra = rvSext(NPC)
        NPC = rvSext(PC + imm)

        # Construct and return result dataclass (new_npc for branches)
        return JumpJalResult(result_0=ra, new_npc=NPC)

    # Optional: downstream can implement real PC state manipulation.
    def branch_target(self, pc: int) -> int:
        return pc + int(self.imm)

class C_addiw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RC1']
    destRegSpecs = ['RC1']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('c_addiw', machInst)
        imm = 0

        imm = sext(CIMM5(self.machInst) | (CIMM1(self.machInst) << 5), 6)

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rc1 = xc.get_int_reg(RC1(self.machInst))

        # Execute

        if RC1(self.machInst) == 0:
            raise IllegalInstFault(
                    "source reg x0", self.machInst)
        Rc1 = (Rc1 + imm)

        # Write destination operands
        xc.set_int_reg(RC1(self.machInst), Rc1)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rc1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if RC1(self.machInst) == 0:
            raise IllegalInstFault(
                    "source reg x0", self.machInst)
        Rc1 = (Rc1 + imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rc1)


class C_li(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['RC1']
    # Instruction category
    category = 'LUI_AUIPC'

    def __init__(self, machInst):
        super().__init__('c_li', machInst)
        imm = 0

        imm = sext(CIMM5(self.machInst) | (CIMM1(self.machInst) << 5), 6)

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands

        # Execute

        # RC1(self.machInst) == 0 is HINT
        Rc1 = imm

        # Write destination operands
        xc.set_int_reg(RC1(self.machInst), Rc1 & 0xFFFFFFFFFFFFFFFF)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # RC1(self.machInst) == 0 is HINT
        Rc1 = imm

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rc1 & 0xFFFFFFFFFFFFFFFF)


class C_addi16sp(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['StackPointerReg']
    destRegSpecs = ['StackPointerReg']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('c_addi16sp', machInst)
        imm = 0

        imm = sext(((CIMM5(self.machInst) & (1 << 4)) >> 0) | ((CIMM5(self.machInst) & (1 << 0)) << 5) | ((CIMM5(self.machInst) & (1 << 3)) << 3) | ((CIMM5(self.machInst) & (0x3 << 1)) << 6) | (CIMM1(self.machInst) << 9), 10)

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        sp = xc.get_int_reg(StackPointerReg(self.machInst))

        # Execute

        if imm == 0:
            raise IllegalInstFault(
                    "immediate = 0", self.machInst)
        sp = rvSext(sp + imm)

        # Write destination operands
        xc.set_int_reg(StackPointerReg(self.machInst), sp)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        sp = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if imm == 0:
            raise IllegalInstFault(
                    "immediate = 0", self.machInst)
        sp = rvSext(sp + imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=sp)


class C_lui(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['RC1']
    # Instruction category
    category = 'LUI_AUIPC'

    def __init__(self, machInst):
        super().__init__('c_lui', machInst)
        imm = 0

        imm = sext(CIMM5(self.machInst) | (CIMM1(self.machInst) << 5), 6) << 12

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands

        # Execute

        # RC1(self.machInst) == 0 is HINT
        if imm == 0:
            raise IllegalInstFault(
                    "immediate = 0", self.machInst)
        Rc1 = imm

        # Write destination operands
        xc.set_int_reg(RC1(self.machInst), Rc1)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # RC1(self.machInst) == 0 is HINT
        if imm == 0:
            raise IllegalInstFault(
                    "immediate = 0", self.machInst)
        Rc1 = imm

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rc1)


class C_srli(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('c_srli', machInst)
        imm = 0

        imm = CIMM5(self.machInst) | (CIMM1(self.machInst) << 5)

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)

        # Execute

        if rvSelect(CIMM1(self.machInst), False, xc.isa.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        if imm == 0:
            pass  # C.SRLI64, HINT for RV32/RV64
        # The MSB can never be 1, hence no need to sign ext.
        Rp1 = (Rp1 & 0xFFFFFFFFFFFFFFFF) >> imm

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rp1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if rvSelect(CIMM1(self.machInst), False, self.machInst.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        if imm == 0:
            pass  # C.SRLI64, HINT for RV32/RV64
        # The MSB can never be 1, hence no need to sign ext.
        Rp1 = (Rp1 & 0xFFFFFFFFFFFFFFFF) >> imm

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rp1)


class C_srai(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('c_srai', machInst)
        imm = 0

        imm = CIMM5(self.machInst) | (CIMM1(self.machInst) << 5)

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)

        # Execute

        if rvSelect(CIMM1(self.machInst), False, xc.isa.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        if imm == 0:
            pass  # C.SRAI64, HINT for RV32/RV64
        Rp1 = rvSext(Rp1) >> imm

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rp1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if rvSelect(CIMM1(self.machInst), False, self.machInst.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        if imm == 0:
            pass  # C.SRAI64, HINT for RV32/RV64
        Rp1 = rvSext(Rp1) >> imm

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rp1)


class C_andi(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('c_andi', machInst)
        imm = 0

        imm = CIMM5(self.machInst)
        if CIMM1(self.machInst) > 0:
            imm |= ~(0x1F)

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)

        # Execute

        Rp1 = rvSext(Rp1 & imm)

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rp1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rp1 = rvSext(Rp1 & imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rp1)


class C_sub(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8', 'RP2 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('c_sub', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)
        Rp2 = xc.get_int_reg(RP2(self.machInst) + 8)

        # Execute

        Rp1 = rvSext(Rp1 - Rp2)

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rp1 = operands.src_val_0
        Rp2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rp1 = rvSext(Rp1 - Rp2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rp1)


class C_xor(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8', 'RP2 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('c_xor', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)
        Rp2 = xc.get_int_reg(RP2(self.machInst) + 8)

        # Execute

        Rp1 = rvSext(Rp1 ^ Rp2)

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rp1 = operands.src_val_0
        Rp2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rp1 = rvSext(Rp1 ^ Rp2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rp1)


class C_or(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8', 'RP2 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('c_or', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)
        Rp2 = xc.get_int_reg(RP2(self.machInst) + 8)

        # Execute

        Rp1 = rvSext(Rp1 | Rp2)

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rp1 = operands.src_val_0
        Rp2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rp1 = rvSext(Rp1 | Rp2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rp1)


class C_and(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8', 'RP2 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('c_and', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)
        Rp2 = xc.get_int_reg(RP2(self.machInst) + 8)

        # Execute

        Rp1 = rvSext(Rp1 & Rp2)

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rp1 = operands.src_val_0
        Rp2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rp1 = rvSext(Rp1 & Rp2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rp1)


class C_subw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8', 'RP2 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('c_subw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rp1 = signed_dword(xc.get_int_reg(RP1(self.machInst) + 8))
        Rp2 = signed_word(xc.get_int_reg(RP2(self.machInst) + 8))

        # Execute

        Rp1 = Rp1 - Rp2

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1 & 0xFFFFFFFFFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rp1 = signed_dword(operands.src_val_0)
        Rp2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rp1 = Rp1 - Rp2

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rp1 & 0xFFFFFFFFFFFFFFFF)


class C_addw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8', 'RP2 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('c_addw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rp1 = signed_dword(xc.get_int_reg(RP1(self.machInst) + 8))
        Rp2 = signed_word(xc.get_int_reg(RP2(self.machInst) + 8))

        # Execute

        Rp1 = Rp1 + Rp2

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1 & 0xFFFFFFFFFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rp1 = signed_dword(operands.src_val_0)
        Rp2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rp1 = Rp1 + Rp2

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rp1 & 0xFFFFFFFFFFFFFFFF)


class C_mul(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntMultOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8', 'RP2 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('c_mul', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rp1 = signed_dword(xc.get_int_reg(RP1(self.machInst) + 8))
        Rp2 = signed_dword(xc.get_int_reg(RP2(self.machInst) + 8))

        # Execute

        Rp1 = rvSext(Rp1 * Rp2)

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1 & 0xFFFFFFFFFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rp1 = signed_dword(operands.src_val_0)
        Rp2 = signed_dword(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rp1 = rvSext(Rp1 * Rp2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rp1 & 0xFFFFFFFFFFFFFFFF)


class C_zext_b(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('c_zext_b', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)

        # Execute

        Rp1 = Rp1 & 0xFF

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rp1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rp1 = Rp1 & 0xFF

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rp1)


class C_sext_b(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('c_sext_b', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)

        # Execute

        Rp1 = sext(Rp1 & 0xFF, 8)

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rp1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rp1 = sext(Rp1 & 0xFF, 8)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rp1)


class C_zext_h(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('c_zext_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)

        # Execute

        Rp1 = Rp1 & 0xFFFF

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rp1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rp1 = Rp1 & 0xFFFF

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rp1)


class C_sext_h(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('c_sext_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)

        # Execute

        Rp1 = sext(Rp1 & 0xFFFF, 16)

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rp1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rp1 = sext(Rp1 & 0xFFFF, 16)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rp1)


class C_zext_w(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('c_zext_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)

        # Execute

        Rp1 = bits(Rp1, 31, 0)

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rp1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rp1 = bits(Rp1, 31, 0)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rp1)


class C_not(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = ['RP1 + 8']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('c_not', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)

        # Execute

        Rp1 = ~Rp1

        # Write destination operands
        xc.set_int_reg(RP1(self.machInst) + 8, Rp1)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rp1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rp1 = ~Rp1

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rp1)


class C_j(Instruction):
    # Instruction flags
    IsControl = True
    IsDirectControl = True
    IsUncondControl = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'JUMP_CJ'

    def __init__(self, machInst):
        super().__init__('c_j', machInst)
        imm = 0

        imm = sext(((CJUMPIMM3TO1(self.machInst) << 1) |
                    (CJUMPIMM4TO4(self.machInst) << 4) |
                    (CJUMPIMM5TO5(self.machInst) << 5) |
                    (CJUMPIMM6TO6(self.machInst) << 6) |
                    (CJUMPIMM7TO7(self.machInst) << 7) |
                    (CJUMPIMM9TO8(self.machInst) << 8) |
                    (CJUMPIMM10TO10(self.machInst) << 10) |
                    (CJUMPIMMSIGN(self.machInst) << 11)), 12)

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        PC = xc.get_pc()

        # Execute

        NPC = rvSext(PC + imm)

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        PC = operands.pc_val

        # Execute (using phased_code with xc refs replaced)

        NPC = rvSext(PC + imm)

        # Construct and return result dataclass (new_npc for branches)
        return JumpCJResult(new_npc=NPC)

    # Optional: downstream can implement real PC state manipulation.
    def branch_target(self, pc: int) -> int:
        return pc + int(self.imm)

class C_beqz(Instruction):
    # Instruction flags
    IsCondControl = True
    IsControl = True
    IsDirectControl = True
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = []
    # Instruction category
    category = 'BRANCH'

    def __init__(self, machInst):
        super().__init__('c_beqz', machInst)
        imm = 0

        imm = sext(((bits(CIMM5(self.machInst), 2, 1) << 1) |
                    (bits(CIMM3(self.machInst), 1, 0) << 3) |
                    (bits(CIMM5(self.machInst), 0, 0) << 5) |
                    (bits(CIMM5(self.machInst), 4, 3) << 6) |
                    (bits(CIMM3(self.machInst), 2, 2) << 8)), 9)

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)
        PC = xc.get_pc()
        NPC = xc.get_npc()

        # Execute

        if rvSext(Rp1) == 0:
            NPC = rvSext(PC + imm)
        else:
            NPC = NPC

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rp1 = operands.src_val_0
        PC = operands.pc_val
        NPC = operands.npc_val

        # Execute (using phased_code with xc refs replaced)

        if rvSext(Rp1) == 0:
            NPC = rvSext(PC + imm)
        else:
            NPC = NPC

        # Construct and return result dataclass (new_npc for branches)
        return BranchResult(new_npc=NPC)

    # Optional: downstream can implement real PC state manipulation.
    def branch_target(self, pc: int) -> int:
        return pc + int(self.imm)

class C_bnez(Instruction):
    # Instruction flags
    IsCondControl = True
    IsControl = True
    IsDirectControl = True
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RP1 + 8']
    destRegSpecs = []
    # Instruction category
    category = 'BRANCH'

    def __init__(self, machInst):
        super().__init__('c_bnez', machInst)
        imm = 0

        imm = sext(((bits(CIMM5(self.machInst), 2, 1) << 1) |
                    (bits(CIMM3(self.machInst), 1, 0) << 3) |
                    (bits(CIMM5(self.machInst), 0, 0) << 5) |
                    (bits(CIMM5(self.machInst), 4, 3) << 6) |
                    (bits(CIMM3(self.machInst), 2, 2) << 8)), 9)

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rp1 = xc.get_int_reg(RP1(self.machInst) + 8)
        PC = xc.get_pc()
        NPC = xc.get_npc()

        # Execute

        if rvSext(Rp1) != 0:
            NPC = rvSext(PC + imm)
        else:
            NPC = NPC

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rp1 = operands.src_val_0
        PC = operands.pc_val
        NPC = operands.npc_val

        # Execute (using phased_code with xc refs replaced)

        if rvSext(Rp1) != 0:
            NPC = rvSext(PC + imm)
        else:
            NPC = NPC

        # Construct and return result dataclass (new_npc for branches)
        return BranchResult(new_npc=NPC)

    # Optional: downstream can implement real PC state manipulation.
    def branch_target(self, pc: int) -> int:
        return pc + int(self.imm)

class C_slli(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RC1']
    destRegSpecs = ['RC1']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('c_slli', machInst)
        imm = 0

        imm = CIMM5(self.machInst) | (CIMM1(self.machInst) << 5)

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rc1 = xc.get_int_reg(RC1(self.machInst))

        # Execute

        if rvSelect(CIMM1(self.machInst), False, xc.isa.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        if imm == 0:
            pass  # C.SLLI64, HINT for RV32/RV64
        # RC1(self.machInst) == 0 is HINT
        Rc1 = rvSext(Rc1 << imm)

        # Write destination operands
        xc.set_int_reg(RC1(self.machInst), Rc1)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rc1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if rvSelect(CIMM1(self.machInst), False, self.machInst.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        if imm == 0:
            pass  # C.SLLI64, HINT for RV32/RV64
        # RC1(self.machInst) == 0 is HINT
        Rc1 = rvSext(Rc1 << imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rc1)


class C_fldsp(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'FloatMemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['StackPointerReg']
    destRegSpecs = ['FC1']
    # Instruction category
    category = 'LSU_FLOAT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('c_fldsp', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = bits(CIMM5(self.machInst), 4, 3) << 3 | CIMM1(self.machInst) << 5 | bits(CIMM5(self.machInst), 2, 0) << 6

        sp = xc.get_int_reg(StackPointerReg(self.machInst))


        EA = rvSext(sp + offset)

        Mem = xc.mem_read(EA, 8)

        Fc1_bits = Mem & 0xFFFFFFFFFFFFFFFF

        xc.set_float_reg(FC1(self.machInst), Fc1_bits)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        sp = operands.src_val_0

        EA = 0

        offset = bits(CIMM5(self.machInst), 4, 3) << 3 | CIMM1(self.machInst) << 5 | bits(CIMM5(self.machInst), 2, 0) << 6


        EA = rvSext(sp + offset)

        result = LsuEaResult(eff_addr=EA)
        return result


class C_lwsp(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['StackPointerReg']
    destRegSpecs = ['RC1']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 4

    def __init__(self, machInst):
        super().__init__('c_lwsp', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = bits(CIMM5(self.machInst), 4, 2) << 2 | CIMM1(self.machInst) << 5 | bits(CIMM5(self.machInst), 1, 0) << 6

        sp = xc.get_int_reg(StackPointerReg(self.machInst))


        EA = rvSext(sp + offset)

        Mem = xc.mem_read(EA, 4)

        if RC1(self.machInst) == 0:
            raise IllegalInstFault(
                    "source reg x0", self.machInst)
        Rc1 = Mem

        xc.set_int_reg(RC1(self.machInst), Rc1)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        sp = operands.src_val_0

        EA = 0

        offset = bits(CIMM5(self.machInst), 4, 2) << 2 | CIMM1(self.machInst) << 5 | bits(CIMM5(self.machInst), 1, 0) << 6


        EA = rvSext(sp + offset)

        result = LsuEaResult(eff_addr=EA)
        return result


class C_flwsp(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'FloatMemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['StackPointerReg']
    destRegSpecs = ['FC1']
    # Instruction category
    category = 'LSU_FLOAT_LOAD'
    # Memory access size (bytes)
    mem_size = 4

    def __init__(self, machInst):
        super().__init__('c_flwsp', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = bits(CIMM5(self.machInst), 4, 2) << 2 | bits(CIMM2(self.machInst), 1, 0) << 6

        sp = xc.get_int_reg(StackPointerReg(self.machInst))


        EA = rvSext(sp + offset)

        Mem = xc.mem_read(EA, 4)

        Fc1_bits = Mem & 0xFFFFFFFF

        xc.set_float_reg(FC1(self.machInst), Fc1_bits)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        sp = operands.src_val_0

        EA = 0

        offset = bits(CIMM5(self.machInst), 4, 2) << 2 | bits(CIMM2(self.machInst), 1, 0) << 6


        EA = rvSext(sp + offset)

        result = LsuEaResult(eff_addr=EA)
        return result


class C_ldsp(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['StackPointerReg']
    destRegSpecs = ['RC1']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('c_ldsp', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = bits(CIMM5(self.machInst), 4, 3) << 3 | CIMM1(self.machInst) << 5 | bits(CIMM5(self.machInst), 2, 0) << 6

        sp = xc.get_int_reg(StackPointerReg(self.machInst))


        EA = sp + offset

        Mem = xc.mem_read(EA, 8)

        if RC1(self.machInst) == 0:
            raise IllegalInstFault(
                    "source reg x0", self.machInst)
        Rc1 = Mem

        xc.set_int_reg(RC1(self.machInst), Rc1)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        sp = operands.src_val_0

        EA = 0

        offset = bits(CIMM5(self.machInst), 4, 3) << 3 | CIMM1(self.machInst) << 5 | bits(CIMM5(self.machInst), 2, 0) << 6


        EA = sp + offset

        result = LsuEaResult(eff_addr=EA)
        return result


class C_jr(Instruction):
    # Instruction flags
    IsControl = True
    IsIndirectControl = True
    IsInteger = True
    IsUncondControl = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RC1']
    destRegSpecs = []
    # Instruction category
    category = 'JUMP_CJR'

    def __init__(self, machInst):
        super().__init__('c_jr', machInst)
        imm = 0
        imm = 0
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rc1 = xc.get_int_reg(RC1(self.machInst))

        # Execute

        if RC1(self.machInst) == 0:
            raise IllegalInstFault(
                    "source reg x0", self.machInst)
        NPC = rvSext(Rc1 & ~0x1)

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rc1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if RC1(self.machInst) == 0:
            raise IllegalInstFault(
                    "source reg x0", self.machInst)
        NPC = rvSext(Rc1 & ~0x1)

        # Construct and return result dataclass
        return JumpCJRResult(new_npc=NPC)

    def branch_target(self, pc: int, rs1_val: int | None = None) -> int:
        if rs1_val is None:
            return pc + int(self.imm)
        return (int(rs1_val) + int(self.imm)) & ~1

class C_mv(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RC2']
    destRegSpecs = ['RC1']
    # Instruction category
    category = 'INT_ALU_CM_MV'

    def __init__(self, machInst):
        super().__init__('c_mv', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rc2 = xc.get_int_reg(RC2(self.machInst))

        # Execute

        # RC1(self.machInst) == 0 is HINT
        Rc1 = rvSext(Rc2)

        # Write destination operands
        xc.set_int_reg(RC1(self.machInst), Rc1)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rc2 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        # RC1(self.machInst) == 0 is HINT
        Rc1 = rvSext(Rc2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rc1)


class C_ebreak(Instruction):
    # Instruction flags
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('c_ebreak', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        misa = xc.readMiscReg(MISCREG_ISA)
        virtualized = misa.rvh and virtualizationEnabled(xc)
        # NB: Semihosting spec requires uncompressed ebreak,
        # so this instruction does not check for semihosting.
        raise BreakpointFault(xc.pcState(), virtualized)

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        misa = xc.readMiscReg(MISCREG_ISA)
        virtualized = misa.rvh and virtualizationEnabled(xc)
        # NB: Semihosting spec requires uncompressed ebreak,
        # so this instruction does not check for semihosting.
        raise BreakpointFault(xc.pcState(), virtualized)

        # Construct and return result dataclass
        return SystemPrivResult()


class C_jalr(Instruction):
    # Instruction flags
    IsCall = True
    IsControl = True
    IsIndirectControl = True
    IsInteger = True
    IsUncondControl = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RC1']
    destRegSpecs = ['ReturnAddrReg']
    # Instruction category
    category = 'JUMP_JALR'

    def __init__(self, machInst):
        super().__init__('c_jalr', machInst)
        imm = 0
        imm = 0
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rc1 = xc.get_int_reg(RC1(self.machInst))
        NPC = xc.get_npc()

        # Execute

        ra = rvSext(NPC)
        NPC = rvSext(Rc1 & ~0x1)

        # Write destination operands
        xc.set_int_reg(ReturnAddrReg(self.machInst), ra)
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rc1 = operands.src_val_0
        NPC = operands.npc_val

        # Execute (using phased_code with xc refs replaced)

        ra = rvSext(NPC)
        NPC = rvSext(Rc1 & ~0x1)

        # Construct and return result dataclass
        return JumpJalrResult(result_0=ra, new_npc=NPC)

    def branch_target(self, pc: int, rs1_val: int | None = None) -> int:
        if rs1_val is None:
            return pc + int(self.imm)
        return (int(rs1_val) + int(self.imm)) & ~1

class C_add(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RC1', 'RC2']
    destRegSpecs = ['RC1']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('c_add', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rc1 = signed_dword(xc.get_int_reg(RC1(self.machInst)))
        Rc2 = signed_dword(xc.get_int_reg(RC2(self.machInst)))

        # Execute

        # RC1(self.machInst) == 0 is HINT
        Rc1 = rvSext(Rc1 + Rc2)

        # Write destination operands
        xc.set_int_reg(RC1(self.machInst), Rc1 & 0xFFFFFFFFFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rc1 = signed_dword(operands.src_val_0)
        Rc2 = signed_dword(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        # RC1(self.machInst) == 0 is HINT
        Rc1 = rvSext(Rc1 + Rc2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rc1 & 0xFFFFFFFFFFFFFFFF)


class Cm_jt(Instruction):
    # Instruction flags
    IsControl = True
    IsIndirectControl = True
    IsUncondControl = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'JUMP_CJ'

    def __init__(self, machInst):
        super().__init__('cm_jt', machInst)
        imm = 0
        # imm computed in execute block
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands

        # Execute

        jvt = xc.read_misc_reg(MISCREG_JVT)
        base = bits(jvt, 63, 6) << 6
        imm = JTINDEX(self.machInst) << 3
        NPC = rvSext((base + imm) & ~0x1)

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        jvt = xc.read_misc_reg(MISCREG_JVT)
        base = bits(jvt, 63, 6) << 6
        imm = JTINDEX(self.machInst) << 3
        NPC = rvSext((base + imm) & ~0x1)

        # Construct and return result dataclass
        return JumpCJResult(new_npc=NPC)

    def branch_target(self, pc: int, rs1_val: int | None = None) -> int:
        if rs1_val is None:
            return pc + int(self.imm)
        return (int(rs1_val) + int(self.imm)) & ~1

class Cm_jalt(Instruction):
    # Instruction flags
    IsCall = True
    IsControl = True
    IsIndirectControl = True
    IsInteger = True
    IsUncondControl = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['ReturnAddrReg']
    # Instruction category
    category = 'JUMP_JALR'

    def __init__(self, machInst):
        super().__init__('cm_jalt', machInst)
        imm = 0
        # imm computed in execute block
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        NPC = xc.get_npc()

        # Execute

        jvt = xc.read_misc_reg(MISCREG_JVT)
        base = bits(jvt, 63, 6) << 6
        imm = JTINDEX(self.machInst) << 3
        ra = rvSext(NPC)
        NPC = rvSext((base + imm) & ~0x1)

        # Write destination operands
        xc.set_int_reg(ReturnAddrReg(self.machInst), ra)
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        NPC = operands.npc_val

        # Execute (using phased_code with xc refs replaced)

        jvt = xc.read_misc_reg(MISCREG_JVT)
        base = bits(jvt, 63, 6) << 6
        imm = JTINDEX(self.machInst) << 3
        ra = rvSext(NPC)
        NPC = rvSext((base + imm) & ~0x1)

        # Construct and return result dataclass
        return JumpJalrResult(result_0=ra, new_npc=NPC)

    def branch_target(self, pc: int, rs1_val: int | None = None) -> int:
        if rs1_val is None:
            return pc + int(self.imm)
        return (int(rs1_val) + int(self.imm)) & ~1

class Cm_mvsa01(Instruction):
    # Instruction flags
    pass  # No flags
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'ZCMP_MV'

    def __init__(self, machInst):
        super().__init__('cm_mvsa01', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        rdrs1 = bits(self.machInst, 9, 7)
        rdrs2 = bits(self.machInst, 4, 2)
        if rdrs1 == 0 or rdrs1 == 2:
            raise IllegalInstFault("invalid rdrs1", self.machInst)
        if rdrs2 == 0 or rdrs2 == 2:
            raise IllegalInstFault("invalid rdrs2", self.machInst)
        val_a0 = xc.get_int_reg(10)
        val_a1 = xc.get_int_reg(11)
        xc.set_int_reg(rdrs1, val_a0)
        xc.set_int_reg(rdrs2 + 8, val_a1)

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        rdrs1 = bits(self.machInst, 9, 7)
        rdrs2 = bits(self.machInst, 4, 2)
        if rdrs1 == 0 or rdrs1 == 2:
            raise IllegalInstFault("invalid rdrs1", self.machInst)
        if rdrs2 == 0 or rdrs2 == 2:
            raise IllegalInstFault("invalid rdrs2", self.machInst)
        val_a0 = xc.get_int_reg(10)
        val_a1 = xc.get_int_reg(11)
        xc.set_int_reg(rdrs1, val_a0)
        xc.set_int_reg(rdrs2 + 8, val_a1)

        # Construct and return result dataclass
        return IntAluRRResult()


class Cm_mva01s(Instruction):
    # Instruction flags
    pass  # No flags
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'ZCMP_MV'

    def __init__(self, machInst):
        super().__init__('cm_mva01s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        rdrs1 = bits(self.machInst, 9, 7)
        rdrs2 = bits(self.machInst, 4, 2)
        if rdrs1 == 0 or rdrs1 == 2:
            raise IllegalInstFault("invalid rdrs1", self.machInst)
        if rdrs2 == 0 or rdrs2 == 2:
            raise IllegalInstFault("invalid rdrs2", self.machInst)
        val_s0 = xc.get_int_reg(rdrs1)
        val_s1 = xc.get_int_reg(rdrs2 + 8)
        xc.set_int_reg(10, val_s0)
        xc.set_int_reg(11, val_s1)

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        rdrs1 = bits(self.machInst, 9, 7)
        rdrs2 = bits(self.machInst, 4, 2)
        if rdrs1 == 0 or rdrs1 == 2:
            raise IllegalInstFault("invalid rdrs1", self.machInst)
        if rdrs2 == 0 or rdrs2 == 2:
            raise IllegalInstFault("invalid rdrs2", self.machInst)
        val_s0 = xc.get_int_reg(rdrs1)
        val_s1 = xc.get_int_reg(rdrs2 + 8)
        xc.set_int_reg(10, val_s0)
        xc.set_int_reg(11, val_s1)

        # Construct and return result dataclass
        return IntAluRRResult()


class Cm_push(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['StackPointerReg']
    destRegSpecs = ['StackPointerReg']
    # Instruction category
    category = 'ZCMP_STACK'

    def __init__(self, machInst):
        super().__init__('cm_push', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        sp = xc.get_int_reg(StackPointerReg(self.machInst))

        # Execute

        rlist = bits(self.machInst, 7, 4)
        spimm = bits(self.machInst, 3, 0)
        if rlist < 4:
            raise IllegalInstFault("rlist < 4", self.machInst)
        reg_list = [1, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]
        if rlist == 15:
            num_regs = 12
            start_idx = 0
        else:
            num_regs = rlist - 3
            start_idx = 12 - num_regs
        rv_type = getattr(self.machInst, "rv_type", 1)
        reg_bytes = 8 if rv_type == 1 else 4
        min_stack = num_regs * reg_bytes
        extra_stack = (spimm + 1) * 16
        stack_adj = max(min_stack, extra_stack)
        sp = xc.get_int_reg(2)
        offset = 0
        for i in range(start_idx, 12):
            reg_num = reg_list[i]
            offset -= reg_bytes
            reg_val = xc.get_int_reg(reg_num)
            xc.mem_write(sp + offset, reg_bytes, reg_val)
        sp = sp - stack_adj
        xc.set_int_reg(2, sp)

        # Write destination operands
        xc.set_int_reg(StackPointerReg(self.machInst), sp)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        sp = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        rlist = bits(self.machInst, 7, 4)
        spimm = bits(self.machInst, 3, 0)
        if rlist < 4:
            raise IllegalInstFault("rlist < 4", self.machInst)
        reg_list = [1, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]
        if rlist == 15:
            num_regs = 12
            start_idx = 0
        else:
            num_regs = rlist - 3
            start_idx = 12 - num_regs
        rv_type = getattr(self.machInst, "rv_type", 1)
        reg_bytes = 8 if rv_type == 1 else 4
        min_stack = num_regs * reg_bytes
        extra_stack = (spimm + 1) * 16
        stack_adj = max(min_stack, extra_stack)
        sp = xc.get_int_reg(2)
        offset = 0
        for i in range(start_idx, 12):
            reg_num = reg_list[i]
            offset -= reg_bytes
            reg_val = xc.get_int_reg(reg_num)
            xc.mem_write(sp + offset, reg_bytes, reg_val)
        sp = sp - stack_adj
        xc.set_int_reg(2, sp)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=sp)


class Cm_pop(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['StackPointerReg']
    destRegSpecs = ['StackPointerReg']
    # Instruction category
    category = 'ZCMP_STACK'

    def __init__(self, machInst):
        super().__init__('cm_pop', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        sp = xc.get_int_reg(StackPointerReg(self.machInst))

        # Execute

        rlist = bits(self.machInst, 7, 4)
        spimm = bits(self.machInst, 3, 0)
        if rlist < 4:
            raise IllegalInstFault("rlist < 4", self.machInst)
        reg_list = [1, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]
        if rlist == 15:
            num_regs = 12
            start_idx = 0
        else:
            num_regs = rlist - 3
            start_idx = 12 - num_regs
        rv_type = getattr(self.machInst, "rv_type", 1)
        reg_bytes = 8 if rv_type == 1 else 4
        min_stack = num_regs * reg_bytes
        extra_stack = (spimm + 1) * 16
        stack_adj = max(min_stack, extra_stack)
        sp = xc.get_int_reg(2)
        sp = sp + stack_adj
        for i in range(start_idx, 12):
            reg_num = reg_list[i]
            reg_val = xc.mem_read(sp, reg_bytes)
            xc.set_int_reg(reg_num, reg_val)
            sp = sp + reg_bytes
        xc.set_int_reg(2, sp)

        # Write destination operands
        xc.set_int_reg(StackPointerReg(self.machInst), sp)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        sp = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        rlist = bits(self.machInst, 7, 4)
        spimm = bits(self.machInst, 3, 0)
        if rlist < 4:
            raise IllegalInstFault("rlist < 4", self.machInst)
        reg_list = [1, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]
        if rlist == 15:
            num_regs = 12
            start_idx = 0
        else:
            num_regs = rlist - 3
            start_idx = 12 - num_regs
        rv_type = getattr(self.machInst, "rv_type", 1)
        reg_bytes = 8 if rv_type == 1 else 4
        min_stack = num_regs * reg_bytes
        extra_stack = (spimm + 1) * 16
        stack_adj = max(min_stack, extra_stack)
        sp = xc.get_int_reg(2)
        sp = sp + stack_adj
        for i in range(start_idx, 12):
            reg_num = reg_list[i]
            reg_val = xc.mem_read(sp, reg_bytes)
            xc.set_int_reg(reg_num, reg_val)
            sp = sp + reg_bytes
        xc.set_int_reg(2, sp)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=sp)


class Cm_popretz(Instruction):
    # Instruction flags
    IsControl = True
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['StackPointerReg']
    destRegSpecs = ['StackPointerReg']
    # Instruction category
    category = 'ZCMP_STACK'

    def __init__(self, machInst):
        super().__init__('cm_popretz', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        sp = xc.get_int_reg(StackPointerReg(self.machInst))

        # Execute

        rlist = bits(self.machInst, 7, 4)
        spimm = bits(self.machInst, 3, 0)
        if rlist < 4:
            raise IllegalInstFault("rlist < 4", self.machInst)
        reg_list = [1, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]
        if rlist == 15:
            num_regs = 12
            start_idx = 0
        else:
            num_regs = rlist - 3
            start_idx = 12 - num_regs
        rv_type = getattr(self.machInst, "rv_type", 1)
        reg_bytes = 8 if rv_type == 1 else 4
        min_stack = num_regs * reg_bytes
        extra_stack = (spimm + 1) * 16
        stack_adj = max(min_stack, extra_stack)
        sp = xc.get_int_reg(2)
        sp = sp + stack_adj
        for i in range(start_idx, 12):
            reg_num = reg_list[i]
            reg_val = xc.mem_read(sp, reg_bytes)
            xc.set_int_reg(reg_num, reg_val)
            sp = sp + reg_bytes
        xc.set_int_reg(2, sp)
        xc.set_int_reg(10, 0)
        return_addr = xc.get_int_reg(1)
        NPC = return_addr

        # Write destination operands
        xc.set_int_reg(StackPointerReg(self.machInst), sp)
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        sp = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        rlist = bits(self.machInst, 7, 4)
        spimm = bits(self.machInst, 3, 0)
        if rlist < 4:
            raise IllegalInstFault("rlist < 4", self.machInst)
        reg_list = [1, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]
        if rlist == 15:
            num_regs = 12
            start_idx = 0
        else:
            num_regs = rlist - 3
            start_idx = 12 - num_regs
        rv_type = getattr(self.machInst, "rv_type", 1)
        reg_bytes = 8 if rv_type == 1 else 4
        min_stack = num_regs * reg_bytes
        extra_stack = (spimm + 1) * 16
        stack_adj = max(min_stack, extra_stack)
        sp = xc.get_int_reg(2)
        sp = sp + stack_adj
        for i in range(start_idx, 12):
            reg_num = reg_list[i]
            reg_val = xc.mem_read(sp, reg_bytes)
            xc.set_int_reg(reg_num, reg_val)
            sp = sp + reg_bytes
        xc.set_int_reg(2, sp)
        xc.set_int_reg(10, 0)
        return_addr = xc.get_int_reg(1)
        NPC = return_addr

        # Construct and return result dataclass
        return IntAluRRResult(result_0=sp, new_npc=NPC)


class Cm_popret(Instruction):
    # Instruction flags
    IsControl = True
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['StackPointerReg']
    destRegSpecs = ['StackPointerReg']
    # Instruction category
    category = 'ZCMP_STACK'

    def __init__(self, machInst):
        super().__init__('cm_popret', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        sp = xc.get_int_reg(StackPointerReg(self.machInst))

        # Execute

        rlist = bits(self.machInst, 7, 4)
        spimm = bits(self.machInst, 3, 0)
        if rlist < 4:
            raise IllegalInstFault("rlist < 4", self.machInst)
        reg_list = [1, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]
        if rlist == 15:
            num_regs = 12
            start_idx = 0
        else:
            num_regs = rlist - 3
            start_idx = 12 - num_regs
        rv_type = getattr(self.machInst, "rv_type", 1)
        reg_bytes = 8 if rv_type == 1 else 4
        min_stack = num_regs * reg_bytes
        extra_stack = (spimm + 1) * 16
        stack_adj = max(min_stack, extra_stack)
        sp = xc.get_int_reg(2)
        sp = sp + stack_adj
        for i in range(start_idx, 12):
            reg_num = reg_list[i]
            reg_val = xc.mem_read(sp, reg_bytes)
            xc.set_int_reg(reg_num, reg_val)
            sp = sp + reg_bytes
        xc.set_int_reg(2, sp)
        return_addr = xc.get_int_reg(1)
        NPC = return_addr

        # Write destination operands
        xc.set_int_reg(StackPointerReg(self.machInst), sp)
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        sp = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        rlist = bits(self.machInst, 7, 4)
        spimm = bits(self.machInst, 3, 0)
        if rlist < 4:
            raise IllegalInstFault("rlist < 4", self.machInst)
        reg_list = [1, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]
        if rlist == 15:
            num_regs = 12
            start_idx = 0
        else:
            num_regs = rlist - 3
            start_idx = 12 - num_regs
        rv_type = getattr(self.machInst, "rv_type", 1)
        reg_bytes = 8 if rv_type == 1 else 4
        min_stack = num_regs * reg_bytes
        extra_stack = (spimm + 1) * 16
        stack_adj = max(min_stack, extra_stack)
        sp = xc.get_int_reg(2)
        sp = sp + stack_adj
        for i in range(start_idx, 12):
            reg_num = reg_list[i]
            reg_val = xc.mem_read(sp, reg_bytes)
            xc.set_int_reg(reg_num, reg_val)
            sp = sp + reg_bytes
        xc.set_int_reg(2, sp)
        return_addr = xc.get_int_reg(1)
        NPC = return_addr

        # Construct and return result dataclass
        return IntAluRRResult(result_0=sp, new_npc=NPC)


class C_fsdsp(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'FloatMemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['StackPointerReg', 'FC2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_FLOAT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('c_fsdsp', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = bits(CIMM5(self.machInst), 4, 2) << 3 | bits(CIMM2(self.machInst), 1, 0) << 6

        sp = xc.get_int_reg(StackPointerReg(self.machInst))
        Fc2_bits = xc.get_float_reg(FC2(self.machInst))


        EA = rvSext(sp + offset)


        Mem = Fc2_bits & 0xFFFFFFFFFFFFFFFF

        xc.mem_write(EA, 8, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        sp = operands.src_val_0
        Fc2_bits = operands.src_val_1

        EA = 0

        offset = bits(CIMM5(self.machInst), 4, 2) << 3 | bits(CIMM2(self.machInst), 1, 0) << 6


        EA = rvSext(sp + offset)

        store_data = Fc2_bits & 0xFFFFFFFFFFFFFFFF
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class C_swsp(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['StackPointerReg', 'RC2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('c_swsp', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = bits(CIMM6(self.machInst), 5, 2) << 2 | bits(CIMM6(self.machInst), 1, 0) << 6

        sp = xc.get_int_reg(StackPointerReg(self.machInst))
        Rc2 = xc.get_int_reg(RC2(self.machInst))


        EA = rvSext(sp + offset)


        Mem = Rc2

        xc.mem_write(EA, 4, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        sp = operands.src_val_0
        Rc2 = operands.src_val_1

        EA = 0

        offset = bits(CIMM6(self.machInst), 5, 2) << 2 | bits(CIMM6(self.machInst), 1, 0) << 6


        EA = rvSext(sp + offset)

        store_data = Rc2
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class C_fswsp(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'FloatMemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['StackPointerReg', 'FC2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_FLOAT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('c_fswsp', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = bits(CIMM6(self.machInst), 5, 2) << 2 | bits(CIMM6(self.machInst), 1, 0) << 6

        sp = xc.get_int_reg(StackPointerReg(self.machInst))
        Fc2_bits = xc.get_float_reg(FC2(self.machInst))


        EA = rvSext(sp + offset)


        Mem = Fc2_bits & 0xFFFFFFFF

        xc.mem_write(EA, 4, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        sp = operands.src_val_0
        Fc2_bits = operands.src_val_1

        EA = 0

        offset = bits(CIMM6(self.machInst), 5, 2) << 2 | bits(CIMM6(self.machInst), 1, 0) << 6


        EA = rvSext(sp + offset)

        store_data = Fc2_bits & 0xFFFFFFFF
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class C_sdsp(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['StackPointerReg', 'RC2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('c_sdsp', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = bits(CIMM6(self.machInst), 5, 3) << 3 | bits(CIMM6(self.machInst), 2, 0) << 6

        sp = xc.get_int_reg(StackPointerReg(self.machInst))
        Rc2 = xc.get_int_reg(RC2(self.machInst))


        EA = sp + offset


        Mem = Rc2

        xc.mem_write(EA, 8, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        sp = operands.src_val_0
        Rc2 = operands.src_val_1

        EA = 0

        offset = bits(CIMM6(self.machInst), 5, 3) << 3 | bits(CIMM6(self.machInst), 2, 0) << 6


        EA = sp + offset

        store_data = Rc2
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Lb(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 1

    def __init__(self, machInst):
        super().__init__('lb', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 1)

        Rd = sext(Mem, 8)

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Lh(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 2

    def __init__(self, machInst):
        super().__init__('lh', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 2)

        Rd = sext(Mem, 16)

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Lw(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 4

    def __init__(self, machInst):
        super().__init__('lw', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 4)

        Rd = sext(Mem, 32)

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Ld(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('ld', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 8)

        Rd = Mem

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Lbu(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 1

    def __init__(self, machInst):
        super().__init__('lbu', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 1)

        Rd = Mem

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Lhu(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 2

    def __init__(self, machInst):
        super().__init__('lhu', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 2)

        Rd = Mem

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Lwu(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 4

    def __init__(self, machInst):
        super().__init__('lwu', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 4)

        Rd = Mem

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Flh(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'FloatMemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'LSU_FLOAT_LOAD'
    # Memory access size (bytes)
    mem_size = 2

    def __init__(self, machInst):
        super().__init__('flh', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 2)

        Fd_bits = Mem

        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Flw(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'FloatMemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'LSU_FLOAT_LOAD'
    # Memory access size (bytes)
    mem_size = 4

    def __init__(self, machInst):
        super().__init__('flw', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 4)

        Fd_bits = Mem

        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Fld(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'FloatMemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'LSU_FLOAT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('fld', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 8)

        Fd_bits = Mem

        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = sext(IMM12(self.machInst), 12)
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Vle8_v(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RS1']

    def __init__(self, machInst):
        super().__init__('vle8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unit-stride load (8-bit elements)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        vd = VD(self.machInst)
        vl = xc.get_vl()
        base_addr = Rs1
        eew = 8
        eewb = 1
        for i in range(vl):
            addr = base_addr + i * eewb
            elem_val = xc.read_memory(addr, eewb)
            xc.write_vec_element(vd, i, eew, elem_val)

        return None


class Vlseg2e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg2e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg3e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg3e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg4e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg4e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg5e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg5e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg6e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg6e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg7e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg7e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg8e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg8e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vl1re8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vl1re8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vl2re8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vl2re8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vl4re8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vl4re8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vl8re8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vl8re8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlm_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlm_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vle8ff_v(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RS1']

    def __init__(self, machInst):
        super().__init__('vle8ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector fault-only-first unit-stride load (8-bit)
        # Simplified: treat as regular load
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        vd = VD(self.machInst)
        vl = xc.get_vl()
        base_addr = Rs1
        eew = 8
        eewb = 1
        for i in range(vl):
            addr = base_addr + i * eewb
            elem_val = xc.read_memory(addr, eewb)
            xc.write_vec_element(vd, i, eew, elem_val)

        return None


class Vlseg2e8ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg2e8ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg3e8ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg3e8ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg4e8ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg4e8ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg5e8ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg5e8ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg6e8ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg6e8ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg7e8ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg7e8ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg8e8ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg8e8ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vluxei8_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vluxei8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[vdElemIdx] = Mem

        return None


class Vlse8_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlse8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vlsseg2e8_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg2e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vlsseg3e8_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg3e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vlsseg4e8_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg4e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vlsseg5e8_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg5e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vlsseg6e8_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg6e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vlsseg7e8_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg7e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vlsseg8e8_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg8e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vloxei8_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vloxei8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[vdElemIdx] = Mem

        return None


class Vle16_v(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RS1']

    def __init__(self, machInst):
        super().__init__('vle16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unit-stride load (16-bit elements)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        vd = VD(self.machInst)
        vl = xc.get_vl()
        base_addr = Rs1
        eew = 16
        eewb = 2
        for i in range(vl):
            addr = base_addr + i * eewb
            elem_val = xc.read_memory(addr, eewb)
            xc.write_vec_element(vd, i, eew, elem_val)

        return None


class Vlseg2e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg2e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg3e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg3e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg4e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg4e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg5e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg5e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg6e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg6e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg7e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg7e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg8e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg8e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vl1re16_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vl1re16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[i] = Mem

        return None


class Vl2re16_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vl2re16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[i] = Mem

        return None


class Vl4re16_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vl4re16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[i] = Mem

        return None


class Vl8re16_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vl8re16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[i] = Mem

        return None


class Vle16ff_v(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RS1']

    def __init__(self, machInst):
        super().__init__('vle16ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector fault-only-first unit-stride load (16-bit)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        vd = VD(self.machInst)
        vl = xc.get_vl()
        base_addr = Rs1
        eew = 16
        eewb = 2
        for i in range(vl):
            addr = base_addr + i * eewb
            elem_val = xc.read_memory(addr, eewb)
            xc.write_vec_element(vd, i, eew, elem_val)

        return None


class Vlseg2e16ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg2e16ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg3e16ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg3e16ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg4e16ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg4e16ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg5e16ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg5e16ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg6e16ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg6e16ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg7e16ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg7e16ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg8e16ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg8e16ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vluxei16_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vluxei16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[vdElemIdx] = Mem

        return None


class Vlse16_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlse16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vlsseg2e16_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg2e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vlsseg3e16_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg3e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vlsseg4e16_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg4e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vlsseg5e16_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg5e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vlsseg6e16_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg6e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vlsseg7e16_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg7e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vlsseg8e16_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg8e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vloxei16_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vloxei16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[vdElemIdx] = Mem

        return None


class Vle32_v(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RS1']

    def __init__(self, machInst):
        super().__init__('vle32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unit-stride load (32-bit elements)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        vd = VD(self.machInst)
        vl = xc.get_vl()
        base_addr = Rs1
        eew = 32
        eewb = 4
        for i in range(vl):
            addr = base_addr + i * eewb
            elem_val = xc.read_memory(addr, eewb)
            xc.write_vec_element(vd, i, eew, elem_val)

        return None


class Vlseg2e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg2e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg3e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg3e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg4e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg4e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg5e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg5e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg6e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg6e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg7e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg7e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg8e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg8e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vl1re32_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vl1re32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vl2re32_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vl2re32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vl4re32_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vl4re32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vl8re32_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vl8re32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vle32ff_v(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RS1']

    def __init__(self, machInst):
        super().__init__('vle32ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector fault-only-first unit-stride load (32-bit)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        vd = VD(self.machInst)
        vl = xc.get_vl()
        base_addr = Rs1
        eew = 32
        eewb = 4
        for i in range(vl):
            addr = base_addr + i * eewb
            elem_val = xc.read_memory(addr, eewb)
            xc.write_vec_element(vd, i, eew, elem_val)

        return None


class Vlseg2e32ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg2e32ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg3e32ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg3e32ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg4e32ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg4e32ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg5e32ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg5e32ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg6e32ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg6e32ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg7e32ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg7e32ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg8e32ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg8e32ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vluxei32_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vluxei32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[vdElemIdx] = Mem

        return None


class Vlse32_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlse32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vlsseg2e32_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg2e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vlsseg3e32_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg3e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vlsseg4e32_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg4e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vlsseg5e32_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg5e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vlsseg6e32_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg6e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vlsseg7e32_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg7e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vlsseg8e32_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg8e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[microIdx] = Mem

        return None


class Vloxei32_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vloxei32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[vdElemIdx] = Mem

        return None


class Vle64_v(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RS1']

    def __init__(self, machInst):
        super().__init__('vle64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unit-stride load (64-bit elements)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        vd = VD(self.machInst)
        vl = xc.get_vl()
        base_addr = Rs1
        eew = 64
        eewb = 8
        for i in range(vl):
            addr = base_addr + i * eewb
            elem_val = xc.read_memory(addr, eewb)
            xc.write_vec_element(vd, i, eew, elem_val)

        return None


class Vlseg2e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg2e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg3e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg3e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg4e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg4e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg5e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg5e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg6e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg6e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg7e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg7e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg8e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg8e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vl1re64_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vl1re64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vl2re64_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vl2re64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vl4re64_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vl4re64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vl8re64_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vl8re64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vle64ff_v(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RS1']

    def __init__(self, machInst):
        super().__init__('vle64ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector fault-only-first unit-stride load (64-bit)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        vd = VD(self.machInst)
        vl = xc.get_vl()
        base_addr = Rs1
        eew = 64
        eewb = 8
        for i in range(vl):
            addr = base_addr + i * eewb
            elem_val = xc.read_memory(addr, eewb)
            xc.write_vec_element(vd, i, eew, elem_val)

        return None


class Vlseg2e64ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg2e64ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg3e64ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg3e64ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg4e64ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg4e64ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg5e64ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg5e64ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg6e64ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg6e64ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg7e64ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg7e64ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vlseg8e64ff_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vlseg8e64ff_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vluxei64_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vluxei64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[vdElemIdx] = Mem

        return None


class Vlse64_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlse64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vlsseg2e64_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg2e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vlsseg3e64_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg3e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vlsseg4e64_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg4e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vlsseg5e64_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg5e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vlsseg6e64_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg6e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vlsseg7e64_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg7e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vlsseg8e64_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vlsseg8e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd = Mem

        return None


class Vloxei64_v(Instruction):
    # Instruction flags
    IsLoad = True
    IsVector = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vloxei64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[vdElemIdx] = Mem

        return None


class Fence(Instruction):
    # Instruction flags
    IsReadBarrier = True
    IsWriteBarrier = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_FENCE'

    def __init__(self, machInst):
        super().__init__('fence', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12);
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands

        # Execute

        # Memory fence - ensures memory ordering
        succ = (self.machInst >> 20) & 0xF
        pred = (self.machInst >> 24) & 0xF
        fm = (self.machInst >> 28) & 0xF
        xc.do_fence(succ, pred, fm)

        # Write destination operands

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # Memory fence - ensures memory ordering
        succ = (self.machInst >> 20) & 0xF
        pred = (self.machInst >> 24) & 0xF
        fm = (self.machInst >> 28) & 0xF
        xc.do_fence(succ, pred, fm)

        # Construct and return result dataclass
        return SystemFenceResult()


class Fence_i(Instruction):
    # Instruction flags
    IsNonSpeculative = True
    IsSerializeAfter = True
    IsSquashAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('fence_i', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12);
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands

        # Execute

        # Instruction fence - synchronizes instruction and data
        xc.do_fence_i()

        # Write destination operands

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # Instruction fence - synchronizes instruction and data
        xc.do_fence_i()

        # Construct and return result dataclass
        return SystemPrivResult()


class Cbo_inval(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 64

    def __init__(self, machInst):
        super().__init__('cbo_inval', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        pass
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1)

        # Cache Block Invalidate - simplified for Python
        # In real hardware, invalidates cache line
        pm = xc.readMiscReg(MISCREG_PRV)
        if pm == RiscvISA.PRV_U:
            # User mode needs senvcfg.cbie check
            # Simplified: assume allowed
            pass
        Mem = 0

        xc.mem_write(EA, 64, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0

        EA = 0
        pass
        EA = rvSext(Rs1)
        store_data = 0
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Cbo_clean(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 64

    def __init__(self, machInst):
        super().__init__('cbo_clean', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        pass
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1)

        # Cache Block Clean - simplified for Python
        pm = xc.readMiscReg(MISCREG_PRV)
        if pm == RiscvISA.PRV_U:
            # User mode needs senvcfg.cbcfe check
            pass
        Mem = 0

        xc.mem_write(EA, 64, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0

        EA = 0
        pass
        EA = rvSext(Rs1)
        store_data = 0
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Cbo_flush(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 64

    def __init__(self, machInst):
        super().__init__('cbo_flush', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        pass
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1)

        # Cache Block Flush - simplified for Python
        pm = xc.readMiscReg(MISCREG_PRV)
        if pm == RiscvISA.PRV_U:
            # User mode needs senvcfg.cbcfe check
            pass
        Mem = 0

        xc.mem_write(EA, 64, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0

        EA = 0
        pass
        EA = rvSext(Rs1)
        store_data = 0
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Cbo_zero(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 64

    def __init__(self, machInst):
        super().__init__('cbo_zero', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        pass
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1)

        # Cache Block Zero - simplified for Python
        pm = xc.readMiscReg(MISCREG_PRV)
        if pm == RiscvISA.PRV_U:
            # User mode needs senvcfg.cbze check
            pass
        Mem = 0

        xc.mem_write(EA, 64, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0

        EA = 0
        pass
        EA = rvSext(Rs1)
        store_data = 0
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Slli(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('slli', machInst)
        imm = 0
        imm = SHAMT6(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        if rvSelect(SHAMT6BIT5(self.machInst), False, xc.isa.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        Rd = rvSext(Rs1 << imm)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if rvSelect(SHAMT6BIT5(self.machInst), False, self.machInst.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        Rd = rvSext(Rs1 << imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Zip(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('zip', machInst)
        imm = 0
        imm = SHAMT5(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = _rvk_emu_zip_32(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_zip_32(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd & 0xFFFFFFFF)


class Sha256sum0(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('sha256sum0', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = _rvk_emu_sha256sum0(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sha256sum0(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd & 0xFFFFFFFF)


class Sha256sum1(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('sha256sum1', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = _rvk_emu_sha256sum1(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sha256sum1(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd & 0xFFFFFFFF)


class Sha256sig0(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('sha256sig0', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = _rvk_emu_sha256sig0(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sha256sig0(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd & 0xFFFFFFFF)


class Sha256sig1(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('sha256sig1', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = _rvk_emu_sha256sig1(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sha256sig1(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd & 0xFFFFFFFF)


class Sha512sum0(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('sha512sum0', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = _rvk_emu_sha512sum0(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sha512sum0(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Sha512sum1(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('sha512sum1', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = _rvk_emu_sha512sum1(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sha512sum1(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Sha512sig0(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('sha512sig0', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = _rvk_emu_sha512sig0(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sha512sig0(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Sha512sig1(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('sha512sig1', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = _rvk_emu_sha512sig1(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sha512sig1(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Sm3p0(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('sm3p0', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = _rvk_emu_sm3p0(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sm3p0(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd & 0xFFFFFFFF)


class Sm3p1(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('sm3p1', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = _rvk_emu_sm3p1(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sm3p1(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd & 0xFFFFFFFF)


class Bseti(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('bseti', machInst)
        imm = 0
        imm = SHAMT6(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        if rvSelect(SHAMT6BIT5(self.machInst), False, xc.isa.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        index = imm & rvSelect(31, 63, xc.isa.rv_type)
        Rd = sext(Rs1 | (1 << index))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if rvSelect(SHAMT6BIT5(self.machInst), False, self.machInst.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        index = imm & rvSelect(31, 63, self.machInst.rv_type)
        Rd = sext(Rs1 | (1 << index))

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Aes64im(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('aes64im', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = _rvk_emu_aes64im(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_aes64im(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Aes64ks1i(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('aes64ks1i', machInst)
        imm = 0
        imm = RNUM(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = _rvk_emu_aes64ks1i(Rs1, imm)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_aes64ks1i(Rs1, imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Bclri(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('bclri', machInst)
        imm = 0
        imm = SHAMT6(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        if rvSelect(SHAMT6BIT5(self.machInst), False, xc.isa.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        index = imm & rvSelect(31, 63, xc.isa.rv_type)
        Rd = sext(Rs1 & (~(1 << index)))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if rvSelect(SHAMT6BIT5(self.machInst), False, self.machInst.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        index = imm & rvSelect(31, 63, self.machInst.rv_type)
        Rd = sext(Rs1 & (~(1 << index)))

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Binvi(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('binvi', machInst)
        imm = 0
        imm = SHAMT6(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        if rvSelect(SHAMT6BIT5(self.machInst), False, xc.isa.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        index = imm & rvSelect(31, 63, xc.isa.rv_type)
        Rd = sext(Rs1 ^ (1 << index))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if rvSelect(SHAMT6BIT5(self.machInst), False, self.machInst.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        index = imm & rvSelect(31, 63, self.machInst.rv_type)
        Rd = sext(Rs1 ^ (1 << index))

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Clz(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('clz', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = clz32(Rs1) if self.machInst.rv_type == RiscvISA.RV32 else clz64(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = clz32(Rs1) if self.machInst.rv_type == RiscvISA.RV32 else clz64(Rs1)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Ctz(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('ctz', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = ctz32(Rs1) if self.machInst.rv_type == RiscvISA.RV32 else ctz64(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = ctz32(Rs1) if self.machInst.rv_type == RiscvISA.RV32 else ctz64(Rs1)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Cpop(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('cpop', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = popCount(bits(Rs1, 31, 0)) if self.machInst.rv_type == RiscvISA.RV32 else popCount(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = popCount(bits(Rs1, 31, 0)) if self.machInst.rv_type == RiscvISA.RV32 else popCount(Rs1)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sext_b(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sext_b', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = sext(Rs1, 8)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = sext(Rs1, 8)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sext_h(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sext_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = sext(Rs1, 16)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = sext(Rs1, 16)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Addi(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('addi', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = rvSext(Rs1 + imm)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(Rs1 + imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Slti(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('slti', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = 1 if rvSext(Rs1) < imm else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = 1 if rvSext(Rs1) < imm else 0

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Sltiu(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('sltiu', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst) & 0xFFFFFFFFFFFFFFFF, 12); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = 1 if Rs1 & 0xFFFFFFFFFFFFFFFF < imm else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = 1 if Rs1 & 0xFFFFFFFFFFFFFFFF < imm else 0

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Xori(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('xori', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = rvSext(Rs1 ^ imm)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(Rs1 ^ imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Srli(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('srli', machInst)
        imm = 0
        imm = SHAMT6(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        if rvSelect(SHAMT6BIT5(self.machInst), False, xc.isa.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)

        Rd = rvSext(Rs1 >> imm)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if rvSelect(SHAMT6BIT5(self.machInst), False, self.machInst.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)

        Rd = rvSext(Rs1 >> imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Unzip(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('unzip', machInst)
        imm = 0
        imm = SHAMT5(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = _rvk_emu_unzip_32(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_unzip_32(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd & 0xFFFFFFFF)


class Orc_b(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('orc_b', machInst)
        imm = 0
        imm = SHAMT6(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        result = 0
        result |= (0xff if bits(Rs1, 7, 0) else 0x0)
        result |= (0xff if bits(Rs1, 15, 8) else 0x0) << 8
        result |= (0xff if bits(Rs1, 23, 16) else 0x0) << 16
        result |= (0xff if bits(Rs1, 31, 24) else 0x0) << 24
        result |= (0xff if bits(Rs1, 39, 32) else 0x0) << 32
        result |= (0xff if bits(Rs1, 47, 40) else 0x0) << 40
        result |= (0xff if bits(Rs1, 55, 48) else 0x0) << 48
        result |= (0xff if bits(Rs1, 63, 56) else 0x0) << 56
        Rd = rvSext(result)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        result = 0
        result |= (0xff if bits(Rs1, 7, 0) else 0x0)
        result |= (0xff if bits(Rs1, 15, 8) else 0x0) << 8
        result |= (0xff if bits(Rs1, 23, 16) else 0x0) << 16
        result |= (0xff if bits(Rs1, 31, 24) else 0x0) << 24
        result |= (0xff if bits(Rs1, 39, 32) else 0x0) << 32
        result |= (0xff if bits(Rs1, 47, 40) else 0x0) << 40
        result |= (0xff if bits(Rs1, 55, 48) else 0x0) << 48
        result |= (0xff if bits(Rs1, 63, 56) else 0x0) << 56
        Rd = rvSext(result)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Srai(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('srai', machInst)
        imm = 0
        imm = SHAMT6(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        if rvSelect(SHAMT6BIT5(self.machInst), False, xc.isa.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)

        Rd = rvSext(Rs1) >> imm

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        if rvSelect(SHAMT6BIT5(self.machInst), False, self.machInst.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)

        Rd = rvSext(Rs1) >> imm

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Bexti(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('bexti', machInst)
        imm = 0
        imm = SHAMT6(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        if rvSelect(SHAMT6BIT5(self.machInst), False, xc.isa.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)

        index = imm & rvSelect(31, 63, xc.isa.rv_type)
        Rd = (Rs1 >> index) & 0x1

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if rvSelect(SHAMT6BIT5(self.machInst), False, self.machInst.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)

        index = imm & rvSelect(31, 63, self.machInst.rv_type)
        Rd = (Rs1 >> index) & 0x1

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Rori(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('rori', machInst)
        imm = 0
        imm = SHAMT6(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        if rvSelect(SHAMT6BIT5(self.machInst), False, xc.isa.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)

        xlen = rvSelect(32, 64, xc.isa.rv_type)
        Rd = sext((Rs1 & 0xFFFFFFFFFFFFFFFF >> imm)
            | (Rs1 << ((xlen - imm) & (xlen - 1))))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if rvSelect(SHAMT6BIT5(self.machInst), False, self.machInst.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)

        xlen = rvSelect(32, 64, self.machInst.rv_type)
        Rd = sext((Rs1 & 0xFFFFFFFFFFFFFFFF >> imm)
            | (Rs1 << ((xlen - imm) & (xlen - 1))))

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Rev8(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('rev8', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        if rvSelect(SHAMT6BIT5(self.machInst), False, xc.isa.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = _rvk_emu_grev_32(Rs1, 0x18)
        else:
            Rd = _rvk_emu_grev_64(Rs1, 0x38)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if rvSelect(SHAMT6BIT5(self.machInst), False, self.machInst.rv_type):
            raise IllegalInstFault(
                    "shmat[5] != 0", self.machInst)
        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = _rvk_emu_grev_32(Rs1, 0x18)
        else:
            Rd = _rvk_emu_grev_64(Rs1, 0x38)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Brev8(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('brev8', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = _rvk_emu_brev8_32(Rs1)
        else:
            Rd = _rvk_emu_brev8_64(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = _rvk_emu_brev8_32(Rs1)
        else:
            Rd = _rvk_emu_brev8_64(Rs1)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Prefetch_i(Instruction):
    # Instruction flags
    IsInstPrefetch = True
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('prefetch_i', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = IMM7(self.machInst) << 5

        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 8)

        temp = Mem; temp = temp


        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0

        offset = IMM7(self.machInst) << 5

        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Prefetch_r(Instruction):
    # Instruction flags
    IsDataPrefetch = True
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('prefetch_r', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = IMM7(self.machInst) << 5

        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 8)

        temp = Mem; temp = temp


        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0

        offset = IMM7(self.machInst) << 5

        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Prefetch_w(Instruction):
    # Instruction flags
    IsDataPrefetch = True
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('prefetch_w', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0

        offset = IMM7(self.machInst) << 5

        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 8)

        temp = Mem; temp = temp


        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0

        offset = IMM7(self.machInst) << 5

        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Ori_hint(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('ori_hint', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = rvSext(Rs1 | imm)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(Rs1 | imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Ori(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('ori', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = rvSext(Rs1 | imm)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(Rs1 | imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Andi(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('andi', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = rvSext(Rs1 & imm)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(Rs1 & imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Auipc(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LUI_AUIPC'

    def __init__(self, machInst):
        super().__init__('auipc', machInst)
        imm = 0
        imm = IMM20(self.machInst);
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        PC = xc.get_pc()

        # Execute

        Rd = sext(PC + (sext(imm, 20) << 12), 64)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        PC = operands.pc_val

        # Execute (using phased_code with xc refs replaced)

        Rd = sext(PC + (sext(imm, 20) << 12), 64)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Addiw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('addiw', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = (Rs1 + imm)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = (Rs1 + imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd & 0xFFFFFFFF)


class Slliw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('slliw', machInst)
        imm = 0
        imm = SHAMT5(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = Rs1 << imm

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = Rs1 << imm

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Slli_uw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('slli_uw', machInst)
        imm = 0
        imm = SHAMT6(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = ((Rs1)) << imm

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = ((Rs1)) << imm

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Clzw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('clzw', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = clz32(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = clz32(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Ctzw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('ctzw', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = ctz32(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = ctz32(Rs1)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Cpopw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('cpopw', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = popCount(bits(Rs1, 31, 0))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = popCount(bits(Rs1, 31, 0))

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Srliw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('srliw', machInst)
        imm = 0
        imm = SHAMT5(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = (Rs1 >> imm)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = (Rs1 >> imm)

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Sraiw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('sraiw', machInst)
        imm = 0
        imm = SHAMT5(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))

        # Execute

        Rd = Rs1 >> imm

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = Rs1 >> imm

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Roriw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RI'

    def __init__(self, machInst):
        super().__init__('roriw', machInst)
        imm = 0
        imm = SHAMT5(self.machInst); 
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        Rd = ((Rs1 >> imm)
            | (Rs1 << ((32 - imm) & (32 - 1))))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = ((Rs1 >> imm)
            | (Rs1 << ((32 - imm) & (32 - 1))))

        # Construct and return result dataclass
        return IntAluRIResult(result_0=Rd)


class Sb(Instruction):
    # Instruction flags
    IsInteger = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 1

    def __init__(self, machInst):
        super().__init__('sb', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM5(self.machInst) | (IMM7(self.machInst) << 5), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        EA = rvSext(Rs1 + offset)

        xc.mem_write(EA, 1, Rs2 & 0xFF)



        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        EA = 0
        offset = sext(IMM5(self.machInst) | (IMM7(self.machInst) << 5), 12)
        EA = rvSext(Rs1 + offset)
        store_data = Rs2 & 0xFF
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Sh(Instruction):
    # Instruction flags
    IsInteger = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 2

    def __init__(self, machInst):
        super().__init__('sh', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM5(self.machInst) | (IMM7(self.machInst) << 5), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        EA = rvSext(Rs1 + offset)

        xc.mem_write(EA, 2, Rs2 & 0xFFFF)



        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        EA = 0
        offset = sext(IMM5(self.machInst) | (IMM7(self.machInst) << 5), 12)
        EA = rvSext(Rs1 + offset)
        store_data = Rs2 & 0xFFFF
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Sw(Instruction):
    # Instruction flags
    IsInteger = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 4

    def __init__(self, machInst):
        super().__init__('sw', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM5(self.machInst) | (IMM7(self.machInst) << 5), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        EA = rvSext(Rs1 + offset)

        xc.mem_write(EA, 4, Rs2 & 0xFFFFFFFF)



        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        EA = 0
        offset = sext(IMM5(self.machInst) | (IMM7(self.machInst) << 5), 12)
        EA = rvSext(Rs1 + offset)
        store_data = Rs2 & 0xFFFFFFFF
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Sd(Instruction):
    # Instruction flags
    IsInteger = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('sd', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM5(self.machInst) | (IMM7(self.machInst) << 5), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        EA = rvSext(Rs1 + offset)

        xc.mem_write(EA, 8, Rs2)



        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        EA = 0
        offset = sext(IMM5(self.machInst) | (IMM7(self.machInst) << 5), 12)
        EA = rvSext(Rs1 + offset)
        store_data = Rs2
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Fsh(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'FloatMemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'FS2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_FLOAT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('fsh', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM5(self.machInst) | (IMM7(self.machInst) << 5), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))

        EA = rvSext(Rs1 + offset)

        Mem = Fs2_bits & 0xFFFF

        xc.mem_write(EA, 2, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0
        Fs2_bits = operands.src_val_1

        EA = 0
        offset = sext(IMM5(self.machInst) | (IMM7(self.machInst) << 5), 12)
        EA = rvSext(Rs1 + offset)
        store_data = Fs2_bits & 0xFFFF
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Fsw(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'FloatMemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'FS2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_FLOAT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('fsw', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM5(self.machInst) | (IMM7(self.machInst) << 5), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))

        EA = rvSext(Rs1 + offset)

        Mem = Fs2_bits & 0xFFFFFFFF

        xc.mem_write(EA, 4, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0
        Fs2_bits = operands.src_val_1

        EA = 0
        offset = sext(IMM5(self.machInst) | (IMM7(self.machInst) << 5), 12)
        EA = rvSext(Rs1 + offset)
        store_data = Fs2_bits & 0xFFFFFFFF
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Fsd(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'FloatMemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'FS2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_FLOAT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('fsd', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = sext(IMM5(self.machInst) | (IMM7(self.machInst) << 5), 12)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))

        EA = rvSext(Rs1 + offset)

        Mem = Fs2_bits & 0xFFFFFFFFFFFFFFFF

        xc.mem_write(EA, 8, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0
        Fs2_bits = operands.src_val_1

        EA = 0
        offset = sext(IMM5(self.machInst) | (IMM7(self.machInst) << 5), 12)
        EA = rvSext(Rs1 + offset)
        store_data = Fs2_bits & 0xFFFFFFFFFFFFFFFF
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Vse8_v(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RS1']

    def __init__(self, machInst):
        super().__init__('vse8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unit-stride store (8-bit elements)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        base_addr = Rs1
        eew = 8
        eewb = 1
        for i in range(vl):
            addr = base_addr + i * eewb
            elem_val = xc.read_vec_element(vs3, i, eew)
            xc.write_memory(addr, eewb, elem_val)

        return None


class Vsseg2e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg2e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg3e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg3e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg4e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg4e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg5e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg5e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg6e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg6e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg7e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg7e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg8e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg8e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vs1r_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vs1r_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vs2r_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vs2r_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vs4r_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vs4r_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vs8r_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vs8r_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsm_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsm_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsuxei8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsuxei8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsse8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsse8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg2e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg2e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg3e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg3e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg4e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg4e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg5e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg5e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg6e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg6e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg7e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg7e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg8e8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg8e8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsoxei8_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsoxei8_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vse16_v(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RS1']

    def __init__(self, machInst):
        super().__init__('vse16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unit-stride store (16-bit elements)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        base_addr = Rs1
        eew = 16
        eewb = 2
        for i in range(vl):
            addr = base_addr + i * eewb
            elem_val = xc.read_vec_element(vs3, i, eew)
            xc.write_memory(addr, eewb, elem_val)

        return None


class Vsseg2e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg2e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg3e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg3e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg4e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg4e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg5e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg5e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg6e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg6e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg7e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg7e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg8e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg8e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsuxei16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsuxei16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsse16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsse16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg2e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg2e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg3e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg3e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg4e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg4e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg5e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg5e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg6e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg6e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg7e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg7e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg8e16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg8e16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsoxei16_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsoxei16_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vse32_v(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RS1']

    def __init__(self, machInst):
        super().__init__('vse32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unit-stride store (32-bit elements)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        base_addr = Rs1
        eew = 32
        eewb = 4
        for i in range(vl):
            addr = base_addr + i * eewb
            elem_val = xc.read_vec_element(vs3, i, eew)
            xc.write_memory(addr, eewb, elem_val)

        return None


class Vsseg2e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg2e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg3e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg3e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg4e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg4e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg5e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg5e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg6e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg6e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg7e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg7e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg8e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg8e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsuxei32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsuxei32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsse32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsse32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg2e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg2e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg3e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg3e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg4e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg4e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg5e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg5e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg6e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg6e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg7e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg7e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg8e32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg8e32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsoxei32_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsoxei32_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vse64_v(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RS1']

    def __init__(self, machInst):
        super().__init__('vse64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unit-stride store (64-bit elements)
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        base_addr = Rs1
        eew = 64
        eewb = 8
        for i in range(vl):
            addr = base_addr + i * eewb
            elem_val = xc.read_vec_element(vs3, i, eew)
            xc.write_memory(addr, eewb, elem_val)

        return None


class Vsseg2e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg2e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg3e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg3e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg4e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg4e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg5e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg5e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg6e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg6e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg7e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg7e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsseg8e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsseg8e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsuxei64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsuxei64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsse64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsse64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg2e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg2e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg3e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg3e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg4e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg4e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg5e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg5e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg6e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg6e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg7e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg7e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vssseg8e64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssseg8e64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Vsoxei64_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsoxei64_v', machInst)

    def execute(self, xc=None, trace_data=None):

        pass

        return None


class Lr_w(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_LR_SC'

    def __init__(self, machInst):
        super().__init__('lr_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute
        EA = rvSext(Rs1)
        Rd = sext(xc.load_reserved(EA, 4), 64)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)
        EA = rvSext(Rs1)
        Rd = sext(xc.load_reserved(EA, 4), 64)
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Sc_w(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_LR_SC'

    def __init__(self, machInst):
        super().__init__('sc_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = rvSext(Rs1)
        success = xc.store_conditional(EA, 4, Rs2)
        Rd = 0 if success else 1
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = rvSext(Rs1)
        success = xc.store_conditional(EA, 4, Rs2)
        Rd = 0 if success else 1
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amoadd_w(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amoadd_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'add')
        Rd = rvSext(old_val)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'add')
        Rd = rvSext(old_val)
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amoswap_w(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amoswap_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'swap')
        Rd = rvSext(old_val)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'swap')
        Rd = rvSext(old_val)
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amoxor_w(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amoxor_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'xor')
        Rd = rvSext(old_val)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'xor')
        Rd = rvSext(old_val)
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amoor_w(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amoor_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'or')
        Rd = rvSext(old_val)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'or')
        Rd = rvSext(old_val)
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amoand_w(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amoand_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'and')
        Rd = rvSext(old_val)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'and')
        Rd = rvSext(old_val)
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amomin_w(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amomin_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'min')
        Rd = rvSext(old_val)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'min')
        Rd = rvSext(old_val)
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amomax_w(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amomax_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'max')
        Rd = rvSext(old_val)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'max')
        Rd = rvSext(old_val)
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amominu_w(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amominu_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'minu')
        Rd = rvSext(old_val)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'minu')
        Rd = rvSext(old_val)
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amomaxu_w(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amomaxu_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'maxu')
        Rd = rvSext(old_val)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = rvSext(Rs1)
        old_val = xc.atomic_rmw(EA, 4, Rs2, 'maxu')
        Rd = rvSext(old_val)
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Lr_d(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_LR_SC'

    def __init__(self, machInst):
        super().__init__('lr_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute
        EA = Rs1
        Rd = xc.load_reserved(EA, 8)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)
        EA = Rs1
        Rd = xc.load_reserved(EA, 8)
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Sc_d(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_LR_SC'

    def __init__(self, machInst):
        super().__init__('sc_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = Rs1
        success = xc.store_conditional(EA, 8, Rs2)
        Rd = 0 if success else 1
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = Rs1
        success = xc.store_conditional(EA, 8, Rs2)
        Rd = 0 if success else 1
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amoadd_d(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amoadd_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'add')
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'add')
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amoswap_d(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amoswap_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'swap')
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'swap')
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amoxor_d(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amoxor_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'xor')
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'xor')
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amoor_d(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amoor_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'or')
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'or')
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amoand_d(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amoand_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'and')
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'and')
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amomin_d(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amomin_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'min')
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'min')
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amomax_d(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amomax_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'max')
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'max')
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amominu_d(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amominu_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'minu')
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'minu')
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Amomaxu_d(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_ATOMIC'

    def __init__(self, machInst):
        super().__init__('amomaxu_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'maxu')
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)
        EA = Rs1
        Rd = xc.atomic_rmw(EA, 8, Rs2, 'maxu')
        # Construct and return result dataclass
        return LsuEaResult(result_0=Rd)


class Add(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('add', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_dword(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = rvSext(Rs1 + Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)
        Rs2 = signed_dword(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(Rs1 + Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sub(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sub', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_dword(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = rvSext(Rs1 - Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)
        Rs2 = signed_dword(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(Rs1 - Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Mul(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntMultOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('mul', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_dword(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = rvSext(Rs1 * Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)
        Rs2 = signed_dword(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(Rs1 * Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sha512sum0r(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sha512sum0r', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = _rvk_emu_sha512sum0r(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sha512sum0r(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd & 0xFFFFFFFF)


class Sha512sum1r(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sha512sum1r', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = _rvk_emu_sha512sum1r(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sha512sum1r(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd & 0xFFFFFFFF)


class Sha512sig0l(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sha512sig0l', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = _rvk_emu_sha512sig0l(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sha512sig0l(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd & 0xFFFFFFFF)


class Sha512sig1l(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sha512sig1l', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = _rvk_emu_sha512sig1l(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sha512sig1l(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd & 0xFFFFFFFF)


class Sha512sig0h(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sha512sig0h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = _rvk_emu_sha512sig0h(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sha512sig0h(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd & 0xFFFFFFFF)


class Sha512sig1h(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sha512sig1h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = _rvk_emu_sha512sig1h(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_sha512sig1h(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd & 0xFFFFFFFF)


class Aes32esi(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('aes32esi', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute
        bs = BS(self.machInst)
        Rd = _rvk_emu_aes32esi(Rs1, Rs2, bs)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)
        bs = BS(self.machInst)
        Rd = _rvk_emu_aes32esi(Rs1, Rs2, bs)
        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd & 0xFFFFFFFF)


class Aes32esmi(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('aes32esmi', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute
        bs = BS(self.machInst)
        Rd = _rvk_emu_aes32esmi(Rs1, Rs2, bs)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)
        bs = BS(self.machInst)
        Rd = _rvk_emu_aes32esmi(Rs1, Rs2, bs)
        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd & 0xFFFFFFFF)


class Aes32dsi(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('aes32dsi', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute
        bs = BS(self.machInst)
        Rd = _rvk_emu_aes32dsi(Rs1, Rs2, bs)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)
        bs = BS(self.machInst)
        Rd = _rvk_emu_aes32dsi(Rs1, Rs2, bs)
        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd & 0xFFFFFFFF)


class Aes32dsmi(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('aes32dsmi', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute
        bs = BS(self.machInst)
        Rd = _rvk_emu_aes32dsmi(Rs1, Rs2, bs)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)
        bs = BS(self.machInst)
        Rd = _rvk_emu_aes32dsmi(Rs1, Rs2, bs)
        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd & 0xFFFFFFFF)


class Sm4ed(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sm4ed', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute
        bs = BS(self.machInst)
        Rd = _rvk_emu_sm4ed(Rs1, Rs2, bs)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)
        bs = BS(self.machInst)
        Rd = _rvk_emu_sm4ed(Rs1, Rs2, bs)
        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd & 0xFFFFFFFF)


class Aes64es(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('aes64es', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_dword(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = _rvk_emu_aes64es(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)
        Rs2 = signed_dword(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_aes64es(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sm4ks(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sm4ks', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute
        bs = BS(self.machInst)
        Rd = _rvk_emu_sm4ks(Rs1, Rs2, bs)
        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd & 0xFFFFFFFF)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)
        bs = BS(self.machInst)
        Rd = _rvk_emu_sm4ks(Rs1, Rs2, bs)
        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd & 0xFFFFFFFF)


class Aes64esm(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('aes64esm', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_dword(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = _rvk_emu_aes64esm(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)
        Rs2 = signed_dword(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_aes64esm(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Aes64ds(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('aes64ds', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_dword(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = _rvk_emu_aes64ds(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)
        Rs2 = signed_dword(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_aes64ds(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Aes64dsm(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('aes64dsm', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_dword(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = _rvk_emu_aes64dsm(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)
        Rs2 = signed_dword(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_aes64dsm(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Aes64ks2(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('aes64ks2', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_dword(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = _rvk_emu_aes64ks2(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)
        Rs2 = signed_dword(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = _rvk_emu_aes64ks2(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sll(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sll', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = sext(Rs1 << rvSelect(bits(Rs2, 4, 0), bits(Rs2, 5, 0), xc.isa.rv_type), 64)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = sext(Rs1 << rvSelect(bits(Rs2, 4, 0), bits(Rs2, 5, 0), self.machInst.rv_type), 64)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Mulh(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntMultOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('mulh', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = mulh(Rs1, Rs2)
        else:
            Rd = mulh(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = mulh(Rs1, Rs2)
        else:
            Rd = mulh(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Clmul(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('clmul', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        result = 0
        for i in range(rvSelect(32, 64, xc.isa.rv_type)):
            if (Rs2 >> i) & 1:
                result ^= Rs1 << i
        Rd = rvSext(result)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        result = 0
        for i in range(rvSelect(32, 64, self.machInst.rv_type)):
            if (Rs2 >> i) & 1:
                result ^= Rs1 << i
        Rd = rvSext(result)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Bset(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('bset', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rs2 &= rvSelect(32 - 1, 64 - 1, xc.isa.rv_type)
        Rd = sext(Rs1 | (1 << Rs2))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rs2 &= rvSelect(32 - 1, 64 - 1, self.machInst.rv_type)
        Rd = sext(Rs1 | (1 << Rs2))

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Bclr(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('bclr', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rs2 &= rvSelect(32 - 1, 64 - 1, xc.isa.rv_type)
        Rd = sext(Rs1 & (~(1 << Rs2)))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rs2 &= rvSelect(32 - 1, 64 - 1, self.machInst.rv_type)
        Rd = sext(Rs1 & (~(1 << Rs2)))

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Rol(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('rol', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        xlen = rvSelect(32, 64, xc.isa.rv_type)
        shamt = Rs2 & (xlen - 1)
        Rd = sext((Rs1 << shamt)
            | (Rs1 & 0xFFFFFFFFFFFFFFFF >> ((xlen - shamt) & (xlen - 1))), 64)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        xlen = rvSelect(32, 64, self.machInst.rv_type)
        shamt = Rs2 & (xlen - 1)
        Rd = sext((Rs1 << shamt)
            | (Rs1 & 0xFFFFFFFFFFFFFFFF >> ((xlen - shamt) & (xlen - 1))), 64)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Binv(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('binv', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rs2 &= rvSelect(32 - 1, 64 - 1, xc.isa.rv_type)
        Rd = sext(Rs1 ^ (1 << Rs2))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rs2 &= rvSelect(32 - 1, 64 - 1, self.machInst.rv_type)
        Rd = sext(Rs1 ^ (1 << Rs2))

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Slt(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('slt', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_dword(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = 1 if rvSext(Rs1) < rvSext(Rs2) else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)
        Rs2 = signed_dword(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = 1 if rvSext(Rs1) < rvSext(Rs2) else 0

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Mulhsu(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntMultOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('mulhsu', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = mulhsu(Rs1, Rs2)
        else:
            Rd = mulhsu(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = mulhsu(Rs1, Rs2)
        else:
            Rd = mulhsu(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Clmulr(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('clmulr', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        result = 0
        xlen = rvSelect(32, 64, xc.isa.rv_type)
        zextRs1 = Rs1 & 0xFFFFFFFFFFFFFFFF
        for i in range(xlen):
            if (Rs2 >> i) & 1:
                result ^= zextRs1 >> (xlen-i-1)
        Rd = rvSext(result)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        result = 0
        xlen = rvSelect(32, 64, self.machInst.rv_type)
        zextRs1 = Rs1 & 0xFFFFFFFFFFFFFFFF
        for i in range(xlen):
            if (Rs2 >> i) & 1:
                result ^= zextRs1 >> (xlen-i-1)
        Rd = rvSext(result)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sh1add(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sh1add', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = rvSext((Rs1 << 1) + Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext((Rs1 << 1) + Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Xperm4(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('xperm4', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = _rvk_emu_xperm4_32(Rs1, Rs2)
        else:
            Rd = _rvk_emu_xperm4_64(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = _rvk_emu_xperm4_32(Rs1, Rs2)
        else:
            Rd = _rvk_emu_xperm4_64(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sltu(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sltu', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = 1 if Rs1 & 0xFFFFFFFFFFFFFFFF < Rs2 & 0xFFFFFFFFFFFFFFFF else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = 1 if Rs1 & 0xFFFFFFFFFFFFFFFF < Rs2 & 0xFFFFFFFFFFFFFFFF else 0

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Mulhu(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntMultOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('mulhu', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = mulhu(Rs1, Rs2)
        else:
            Rd = mulhu(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = mulhu(Rs1, Rs2)
        else:
            Rd = mulhu(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Clmulh(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('clmulh', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        result = 0
        xlen = rvSelect(32, 64, xc.isa.rv_type)
        zextRs1 = Rs1 & 0xFFFFFFFFFFFFFFFF
        for i in range(1, xlen):
            if (Rs2 >> i) & 1:
                result ^= zextRs1 >> (xlen-i)
        # The MSB can never be 1, no need to sign extend.
        Rd = result

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        result = 0
        xlen = rvSelect(32, 64, self.machInst.rv_type)
        zextRs1 = Rs1 & 0xFFFFFFFFFFFFFFFF
        for i in range(1, xlen):
            if (Rs2 >> i) & 1:
                result ^= zextRs1 >> (xlen-i)
        # The MSB can never be 1, no need to sign extend.
        Rd = result

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Xor(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('xor', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = rvSext(Rs1 ^ Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(Rs1 ^ Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Div(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntDivOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('div', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = div(Rs1, Rs2)
        else:
            Rd = div(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = div(Rs1, Rs2)
        else:
            Rd = div(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Pack(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('pack', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        xlen = rvSelect(32, 64, xc.isa.rv_type)
        Rd = sext(
            (bits(Rs2, xlen/2-1, 0, 64) << (xlen / 2)) | \
            bits(Rs1, xlen/2-1, 0)
        )

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        xlen = rvSelect(32, 64, self.machInst.rv_type)
        Rd = sext(
            (bits(Rs2, xlen/2-1, 0, 64) << (xlen / 2)) | \
            bits(Rs1, xlen/2-1, 0)
        )

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Min(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('min', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_dword(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = minrvSext(sext(Rs1), (Rs2))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)
        Rs2 = signed_dword(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = minrvSext(sext(Rs1), (Rs2))

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sh2add(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sh2add', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = rvSext((Rs1 << 2) + Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext((Rs1 << 2) + Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Xperm8(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('xperm8', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = _rvk_emu_xperm8_32(Rs1, Rs2)
        else:
            Rd = _rvk_emu_xperm8_64(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = _rvk_emu_xperm8_32(Rs1, Rs2)
        else:
            Rd = _rvk_emu_xperm8_64(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Xnor(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('xnor', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = rvSext(~(Rs1 ^ Rs2))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(~(Rs1 ^ Rs2))

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Srl(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('srl', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = sext((Rs1 & 0xFFFFFFFFFFFFFFFF) >>
                    rvSelect(bits(Rs2, 4, 0), bits(Rs2, 5, 0), xc.isa.rv_type), 64)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = sext((Rs1 & 0xFFFFFFFFFFFFFFFF) >>
                    rvSelect(bits(Rs2, 4, 0), bits(Rs2, 5, 0), self.machInst.rv_type), 64)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Divu(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntDivOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('divu', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = divu(Rs1, Rs2)
        else:
            Rd = divu(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = divu(Rs1, Rs2)
        else:
            Rd = divu(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Czero_eqz(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('czero_eqz', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = 0 if rvSext(Rs2) == 0 else rvSext(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = 0 if rvSext(Rs2) == 0 else rvSext(Rs1)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sra(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sra', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = rvSext(Rs1) >> rvSelect(bits(Rs2, 4, 0), bits(Rs2, 5, 0), xc.isa.rv_type)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(Rs1) >> rvSelect(bits(Rs2, 4, 0), bits(Rs2, 5, 0), self.machInst.rv_type)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Minu(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('minu', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = sext(min(Rs1, Rs2))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = sext(min(Rs1, Rs2))

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Bext(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('bext', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rs2 &= (rvSelect(32, 64, xc.isa.rv_type) - 1)
        # It doesn't need to sign ext because MSB is always 0
        Rd = (Rs1 >> Rs2) & 0x1

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rs2 &= (rvSelect(32, 64, self.machInst.rv_type) - 1)
        # It doesn't need to sign ext because MSB is always 0
        Rd = (Rs1 >> Rs2) & 0x1

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Ror(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('ror', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        xlen = rvSelect(32, 64, xc.isa.rv_type)
        shamt = Rs2 & (xlen - 1)
        Rd = sext((Rs1 & 0xFFFFFFFFFFFFFFFF >> shamt)
            | (Rs1 << ((xlen - shamt) & (xlen - 1))))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        xlen = rvSelect(32, 64, self.machInst.rv_type)
        shamt = Rs2 & (xlen - 1)
        Rd = sext((Rs1 & 0xFFFFFFFFFFFFFFFF >> shamt)
            | (Rs1 << ((xlen - shamt) & (xlen - 1))))

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Or(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('or', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = rvSext(Rs1 | Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(Rs1 | Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Rem(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntDivOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('rem', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = rem(Rs1, Rs2)
        else:
            Rd = rem(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = rem(Rs1, Rs2)
        else:
            Rd = rem(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Max(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('max', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_dword(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = maxrvSext(sext(Rs1), (Rs2))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)
        Rs2 = signed_dword(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = maxrvSext(sext(Rs1), (Rs2))

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sh3add(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sh3add', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = rvSext((Rs1 << 3) + Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext((Rs1 << 3) + Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Orn(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('orn', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = rvSext(Rs1 | ~Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(Rs1 | ~Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class And(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('and', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = rvSext(Rs1 & Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(Rs1 & Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Remu(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntDivOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('remu', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = remu(Rs1, Rs2)
        else:
            Rd = remu(Rs1, Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        if self.machInst.rv_type == RiscvISA.RV32:
            Rd = remu(Rs1, Rs2)
        else:
            Rd = remu(Rs1, Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Packh(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('packh', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        # It doesn't need to sign ext as MSB is always 0
        Rd = (Rs2 << 8) | Rs1

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        # It doesn't need to sign ext as MSB is always 0
        Rd = (Rs2 << 8) | Rs1

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Maxu(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('maxu', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = sext(max(Rs1, Rs2))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = sext(max(Rs1, Rs2))

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Czero_nez(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('czero_nez', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = 0 if rvSext(Rs2) != 0 else rvSext(Rs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = 0 if rvSext(Rs2) != 0 else rvSext(Rs1)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Andn(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('andn', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = rvSext(Rs1 & ~Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(Rs1 & ~Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Lui(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LUI_AUIPC'

    def __init__(self, machInst):
        super().__init__('lui', machInst)
        imm = 0
        imm = IMM20(self.machInst);
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands

        # Execute

        Rd = (sext(imm, 20) << 12)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        Rd = (sext(imm, 20) << 12)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Addw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('addw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = Rs1 + Rs2

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = Rs1 + Rs2

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Mulw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntMultOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('mulw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = (Rs1*Rs2)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = (Rs1*Rs2)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Add_uw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('add_uw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = Rs1 + Rs2

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = Rs1 + Rs2

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Subw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('subw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = Rs1 - Rs2

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = Rs1 - Rs2

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sllw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sllw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = Rs1 << bits(Rs2, 4, 0)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = Rs1 << bits(Rs2, 4, 0)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Rolw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('rolw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        shamt = Rs2 & (32 - 1)
        Rd = ((Rs1 << shamt)
            | (Rs1 >> ((32 - shamt) & (32 - 1))))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        shamt = Rs2 & (32 - 1)
        Rd = ((Rs1 << shamt)
            | (Rs1 >> ((32 - shamt) & (32 - 1))))

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sh1add_uw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sh1add_uw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = ((Rs1) << 1) + Rs2

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = ((Rs1) << 1) + Rs2

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Divw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntDivOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('divw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = sext(div(Rs1, Rs2), 64)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = sext(div(Rs1, Rs2), 64)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Packw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('packw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = sext((Rs2 << 16) | Rs1, 32)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = sext((Rs2 << 16) | Rs1, 32)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sh2add_uw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sh2add_uw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = ((Rs1) << 2) + Rs2

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = ((Rs1) << 2) + Rs2

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Srlw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('srlw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = (Rs1 >> bits(Rs2, 4, 0))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = (Rs1 >> bits(Rs2, 4, 0))

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Divuw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntDivOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('divuw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = sext(divu(Rs1, Rs2, 32))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = sext(divu(Rs1, Rs2, 32))

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sraw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sraw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = Rs1 >> bits(Rs2, 4, 0)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = Rs1 >> bits(Rs2, 4, 0)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Rorw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('rorw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        shamt = Rs2 & (32 - 1)
        Rd = ((Rs1 >> shamt)
            | (Rs1 << ((32 - shamt) & (32 - 1))))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        shamt = Rs2 & (32 - 1)
        Rd = ((Rs1 >> shamt)
            | (Rs1 << ((32 - shamt) & (32 - 1))))

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Remw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntDivOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('remw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_word(xc.get_int_reg(RS2(self.machInst)))

        # Execute

        Rd = sext(rem(Rs1, Rs2), 64)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)
        Rs2 = signed_word(operands.src_val_1)

        # Execute (using phased_code with xc refs replaced)

        Rd = sext(rem(Rs1, Rs2), 64)

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Sh3add_uw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('sh3add_uw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = ((Rs1) << 3) + Rs2

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = ((Rs1) << 3) + Rs2

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Remuw(Instruction):
    # Instruction flags
    IsInteger = True
    # Operation class
    opClass = 'IntDivOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('remuw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        Rd = sext(remu(Rs1, Rs2, 32))

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Rd = sext(remu(Rs1, Rs2, 32))

        # Construct and return result dataclass
        return IntAluRRResult(result_0=Rd)


class Fmadd_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultAccOp'
    # Register operand counts
    numSrcRegs = 3
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2', 'FS3']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_FMA'

    def __init__(self, machInst):
        super().__init__('fmadd_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0
        Fs3_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))
        Fs3_bits = xc.get_float_reg(FS3(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        fs3 = bits_to_float32(Fs3_bits)
        Fd_bits = float32_to_bits(fs1 * fs2 + fs3)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1
        Fs3_bits = operands.src_val_2

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        fs3 = bits_to_float32(Fs3_bits)
        Fd_bits = float32_to_bits(fs1 * fs2 + fs3)

        # Construct and return result dataclass
        return FpuFMAResult(result_0=Fd_bits)


class Fmadd_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultAccOp'
    # Register operand counts
    numSrcRegs = 3
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2', 'FS3']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_FMA'

    def __init__(self, machInst):
        super().__init__('fmadd_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0
        Fs3_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))
        Fs3_bits = xc.get_float_reg(FS3(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        fs3 = bits_to_float64(Fs3_bits)
        Fd_bits = float64_to_bits(fs1 * fs2 + fs3)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1
        Fs3_bits = operands.src_val_2

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        fs3 = bits_to_float64(Fs3_bits)
        Fd_bits = float64_to_bits(fs1 * fs2 + fs3)

        # Construct and return result dataclass
        return FpuFMAResult(result_0=Fd_bits)


class Fmadd_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultAccOp'
    # Register operand counts
    numSrcRegs = 3
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2', 'FS3']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_FMA'

    def __init__(self, machInst):
        super().__init__('fmadd_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0
        Fs3_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))
        Fs3_bits = xc.get_float_reg(FS3(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        fs3 = bits_to_float16(Fs3_bits)
        Fd_bits = float16_to_bits(fs1 * fs2 + fs3)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1
        Fs3_bits = operands.src_val_2

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        fs3 = bits_to_float16(Fs3_bits)
        Fd_bits = float16_to_bits(fs1 * fs2 + fs3)

        # Construct and return result dataclass
        return FpuFMAResult(result_0=Fd_bits)


class Fmsub_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultAccOp'
    # Register operand counts
    numSrcRegs = 3
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2', 'FS3']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_FMA'

    def __init__(self, machInst):
        super().__init__('fmsub_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0
        Fs3_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))
        Fs3_bits = xc.get_float_reg(FS3(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        fs3 = bits_to_float32(Fs3_bits)
        Fd_bits = float32_to_bits(fs1 * fs2 - fs3)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1
        Fs3_bits = operands.src_val_2

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        fs3 = bits_to_float32(Fs3_bits)
        Fd_bits = float32_to_bits(fs1 * fs2 - fs3)

        # Construct and return result dataclass
        return FpuFMAResult(result_0=Fd_bits)


class Fmsub_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultAccOp'
    # Register operand counts
    numSrcRegs = 3
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2', 'FS3']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_FMA'

    def __init__(self, machInst):
        super().__init__('fmsub_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0
        Fs3_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))
        Fs3_bits = xc.get_float_reg(FS3(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        fs3 = bits_to_float64(Fs3_bits)
        Fd_bits = float64_to_bits(fs1 * fs2 - fs3)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1
        Fs3_bits = operands.src_val_2

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        fs3 = bits_to_float64(Fs3_bits)
        Fd_bits = float64_to_bits(fs1 * fs2 - fs3)

        # Construct and return result dataclass
        return FpuFMAResult(result_0=Fd_bits)


class Fmsub_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultAccOp'
    # Register operand counts
    numSrcRegs = 3
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2', 'FS3']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_FMA'

    def __init__(self, machInst):
        super().__init__('fmsub_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0
        Fs3_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))
        Fs3_bits = xc.get_float_reg(FS3(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        fs3 = bits_to_float16(Fs3_bits)
        Fd_bits = float16_to_bits(fs1 * fs2 - fs3)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1
        Fs3_bits = operands.src_val_2

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        fs3 = bits_to_float16(Fs3_bits)
        Fd_bits = float16_to_bits(fs1 * fs2 - fs3)

        # Construct and return result dataclass
        return FpuFMAResult(result_0=Fd_bits)


class Fnmsub_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultAccOp'
    # Register operand counts
    numSrcRegs = 3
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2', 'FS3']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_FMA'

    def __init__(self, machInst):
        super().__init__('fnmsub_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0
        Fs3_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))
        Fs3_bits = xc.get_float_reg(FS3(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        fs3 = bits_to_float32(Fs3_bits)
        Fd_bits = float32_to_bits(-(fs1 * fs2) + fs3)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1
        Fs3_bits = operands.src_val_2

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        fs3 = bits_to_float32(Fs3_bits)
        Fd_bits = float32_to_bits(-(fs1 * fs2) + fs3)

        # Construct and return result dataclass
        return FpuFMAResult(result_0=Fd_bits)


class Fnmsub_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultAccOp'
    # Register operand counts
    numSrcRegs = 3
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2', 'FS3']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_FMA'

    def __init__(self, machInst):
        super().__init__('fnmsub_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0
        Fs3_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))
        Fs3_bits = xc.get_float_reg(FS3(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        fs3 = bits_to_float64(Fs3_bits)
        Fd_bits = float64_to_bits(-(fs1 * fs2) + fs3)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1
        Fs3_bits = operands.src_val_2

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        fs3 = bits_to_float64(Fs3_bits)
        Fd_bits = float64_to_bits(-(fs1 * fs2) + fs3)

        # Construct and return result dataclass
        return FpuFMAResult(result_0=Fd_bits)


class Fnmsub_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultAccOp'
    # Register operand counts
    numSrcRegs = 3
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2', 'FS3']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_FMA'

    def __init__(self, machInst):
        super().__init__('fnmsub_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0
        Fs3_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))
        Fs3_bits = xc.get_float_reg(FS3(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        fs3 = bits_to_float16(Fs3_bits)
        Fd_bits = float16_to_bits(-(fs1 * fs2) + fs3)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1
        Fs3_bits = operands.src_val_2

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        fs3 = bits_to_float16(Fs3_bits)
        Fd_bits = float16_to_bits(-(fs1 * fs2) + fs3)

        # Construct and return result dataclass
        return FpuFMAResult(result_0=Fd_bits)


class Fnmadd_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultAccOp'
    # Register operand counts
    numSrcRegs = 3
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2', 'FS3']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_FMA'

    def __init__(self, machInst):
        super().__init__('fnmadd_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0
        Fs3_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))
        Fs3_bits = xc.get_float_reg(FS3(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        fs3 = bits_to_float32(Fs3_bits)
        Fd_bits = float32_to_bits(-(fs1 * fs2) - fs3)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1
        Fs3_bits = operands.src_val_2

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        fs3 = bits_to_float32(Fs3_bits)
        Fd_bits = float32_to_bits(-(fs1 * fs2) - fs3)

        # Construct and return result dataclass
        return FpuFMAResult(result_0=Fd_bits)


class Fnmadd_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultAccOp'
    # Register operand counts
    numSrcRegs = 3
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2', 'FS3']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_FMA'

    def __init__(self, machInst):
        super().__init__('fnmadd_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0
        Fs3_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))
        Fs3_bits = xc.get_float_reg(FS3(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        fs3 = bits_to_float64(Fs3_bits)
        Fd_bits = float64_to_bits(-(fs1 * fs2) - fs3)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1
        Fs3_bits = operands.src_val_2

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        fs3 = bits_to_float64(Fs3_bits)
        Fd_bits = float64_to_bits(-(fs1 * fs2) - fs3)

        # Construct and return result dataclass
        return FpuFMAResult(result_0=Fd_bits)


class Fnmadd_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultAccOp'
    # Register operand counts
    numSrcRegs = 3
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2', 'FS3']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_FMA'

    def __init__(self, machInst):
        super().__init__('fnmadd_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0
        Fs3_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))
        Fs3_bits = xc.get_float_reg(FS3(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        fs3 = bits_to_float16(Fs3_bits)
        Fd_bits = float16_to_bits(-(fs1 * fs2) - fs3)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1
        Fs3_bits = operands.src_val_2

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        fs3 = bits_to_float16(Fs3_bits)
        Fd_bits = float16_to_bits(-(fs1 * fs2) - fs3)

        # Construct and return result dataclass
        return FpuFMAResult(result_0=Fd_bits)


class Fadd_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fadd_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        Fd_bits = float32_to_bits(fs1 + fs2)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        Fd_bits = float32_to_bits(fs1 + fs2)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fadd_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fadd_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        Fd_bits = float64_to_bits(fs1 + fs2)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        Fd_bits = float64_to_bits(fs1 + fs2)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fadd_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fadd_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        Fd_bits = float16_to_bits(fs1 + fs2)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        Fd_bits = float16_to_bits(fs1 + fs2)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fsub_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fsub_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        Fd_bits = float32_to_bits(fs1 - fs2)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        Fd_bits = float32_to_bits(fs1 - fs2)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fsub_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fsub_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        Fd_bits = float64_to_bits(fs1 - fs2)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        Fd_bits = float64_to_bits(fs1 - fs2)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fsub_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fsub_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        Fd_bits = float16_to_bits(fs1 - fs2)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        Fd_bits = float16_to_bits(fs1 - fs2)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fmul_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fmul_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        Fd_bits = float32_to_bits(fs1 * fs2)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        Fd_bits = float32_to_bits(fs1 * fs2)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fmul_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fmul_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        Fd_bits = float64_to_bits(fs1 * fs2)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        Fd_bits = float64_to_bits(fs1 * fs2)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fmul_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMultOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fmul_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        Fd_bits = float16_to_bits(fs1 * fs2)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        Fd_bits = float16_to_bits(fs1 * fs2)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fdiv_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatDivOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fdiv_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        Fd_bits = float32_to_bits(fs1 / fs2)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        Fd_bits = float32_to_bits(fs1 / fs2)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fdiv_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatDivOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fdiv_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        Fd_bits = float64_to_bits(fs1 / fs2)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        Fd_bits = float64_to_bits(fs1 / fs2)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fdiv_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatDivOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fdiv_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        Fd_bits = float16_to_bits(fs1 / fs2)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        Fd_bits = float16_to_bits(fs1 / fs2)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fsgnj_s(Instruction):
    # Instruction flags
    pass  # No flags
    # Operation class
    opClass = 'FloatMiscOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('fsgnj_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands

        # Read source operands


        fs1 = xc.get_float_reg(FS1(self.machInst))
        fs2 = xc.get_float_reg(FS2(self.machInst))
        sign = (fs2 >> 31) & 1
        xc.set_float_reg(FD(self.machInst), (fs1 & 0x7FFFFFFF) | (sign << 31))

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        fs1 = xc.get_float_reg(FS1(self.machInst))
        fs2 = xc.get_float_reg(FS2(self.machInst))
        sign = (fs2 >> 31) & 1
        xc.set_float_reg(FD(self.machInst), (fs1 & 0x7FFFFFFF) | (sign << 31))

        # Construct and return result dataclass
        return IntAluRRResult()


class Fsgnjn_s(Instruction):
    # Instruction flags
    pass  # No flags
    # Operation class
    opClass = 'FloatMiscOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('fsgnjn_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands

        # Read source operands


        fs1 = xc.get_float_reg(FS1(self.machInst))
        fs2 = xc.get_float_reg(FS2(self.machInst))
        sign = (~(fs2 >> 31)) & 1
        xc.set_float_reg(FD(self.machInst), (fs1 & 0x7FFFFFFF) | (sign << 31))

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        fs1 = xc.get_float_reg(FS1(self.machInst))
        fs2 = xc.get_float_reg(FS2(self.machInst))
        sign = (~(fs2 >> 31)) & 1
        xc.set_float_reg(FD(self.machInst), (fs1 & 0x7FFFFFFF) | (sign << 31))

        # Construct and return result dataclass
        return IntAluRRResult()


class Fsgnjx_s(Instruction):
    # Instruction flags
    pass  # No flags
    # Operation class
    opClass = 'FloatMiscOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('fsgnjx_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands

        # Read source operands


        fs1 = xc.get_float_reg(FS1(self.machInst))
        fs2 = xc.get_float_reg(FS2(self.machInst))
        sign = ((fs1 ^ fs2) >> 31) & 1
        xc.set_float_reg(FD(self.machInst), (fs1 & 0x7FFFFFFF) | (sign << 31))

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        fs1 = xc.get_float_reg(FS1(self.machInst))
        fs2 = xc.get_float_reg(FS2(self.machInst))
        sign = ((fs1 ^ fs2) >> 31) & 1
        xc.set_float_reg(FD(self.machInst), (fs1 & 0x7FFFFFFF) | (sign << 31))

        # Construct and return result dataclass
        return IntAluRRResult()


class Fsgnj_d(Instruction):
    # Instruction flags
    pass  # No flags
    # Operation class
    opClass = 'FloatMiscOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('fsgnj_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands

        # Read source operands


        fs1 = xc.get_float_reg(FS1(self.machInst))
        fs2 = xc.get_float_reg(FS2(self.machInst))
        xc.set_float_reg(FD(self.machInst), (fs1 & 0x8000000000000000) | (fs2 & 0x7FFFFFFFFFFFFFFF))

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        fs1 = xc.get_float_reg(FS1(self.machInst))
        fs2 = xc.get_float_reg(FS2(self.machInst))
        xc.set_float_reg(FD(self.machInst), (fs1 & 0x8000000000000000) | (fs2 & 0x7FFFFFFFFFFFFFFF))

        # Construct and return result dataclass
        return IntAluRRResult()


class Fsgnjn_d(Instruction):
    # Instruction flags
    pass  # No flags
    # Operation class
    opClass = 'FloatMiscOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('fsgnjn_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands

        # Read source operands


        fs1 = xc.get_float_reg(FS1(self.machInst))
        fs2 = xc.get_float_reg(FS2(self.machInst))
        xc.set_float_reg(FD(self.machInst), (fs1 & 0x8000000000000000) | ((~fs2) & 0x7FFFFFFFFFFFFFFF))

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        fs1 = xc.get_float_reg(FS1(self.machInst))
        fs2 = xc.get_float_reg(FS2(self.machInst))
        xc.set_float_reg(FD(self.machInst), (fs1 & 0x8000000000000000) | ((~fs2) & 0x7FFFFFFFFFFFFFFF))

        # Construct and return result dataclass
        return IntAluRRResult()


class Fsgnjx_d(Instruction):
    # Instruction flags
    pass  # No flags
    # Operation class
    opClass = 'FloatMiscOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'INT_ALU_RR'

    def __init__(self, machInst):
        super().__init__('fsgnjx_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands

        # Read source operands


        fs1 = xc.get_float_reg(FS1(self.machInst))
        fs2 = xc.get_float_reg(FS2(self.machInst))
        xc.set_float_reg(FD(self.machInst), (fs1 & 0x8000000000000000) | ((fs1 ^ fs2) & 0x7FFFFFFFFFFFFFFF))

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        fs1 = xc.get_float_reg(FS1(self.machInst))
        fs2 = xc.get_float_reg(FS2(self.machInst))
        xc.set_float_reg(FD(self.machInst), (fs1 & 0x8000000000000000) | ((fs1 ^ fs2) & 0x7FFFFFFFFFFFFFFF))

        # Construct and return result dataclass
        return IntAluRRResult()


class Fsgnj_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMiscOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fsgnj_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = Fs1_bits & 0xFFFF
        fs2 = Fs2_bits & 0xFFFF
        sign = (fs2 >> 15) & 1
        Fd_bits = (fs1 & 0x7FFF) | (sign << 15)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = Fs1_bits & 0xFFFF
        fs2 = Fs2_bits & 0xFFFF
        sign = (fs2 >> 15) & 1
        Fd_bits = (fs1 & 0x7FFF) | (sign << 15)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fsgnjn_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMiscOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fsgnjn_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = Fs1_bits & 0xFFFF
        fs2 = Fs2_bits & 0xFFFF
        sign = (~(fs2 >> 15)) & 1
        Fd_bits = (fs1 & 0x7FFF) | (sign << 15)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = Fs1_bits & 0xFFFF
        fs2 = Fs2_bits & 0xFFFF
        sign = (~(fs2 >> 15)) & 1
        Fd_bits = (fs1 & 0x7FFF) | (sign << 15)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fsgnjx_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatMiscOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fsgnjx_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = Fs1_bits & 0xFFFF
        fs2 = Fs2_bits & 0xFFFF
        sign = ((fs1 ^ fs2) >> 15) & 1
        Fd_bits = (fs1 & 0x7FFF) | (sign << 15)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = Fs1_bits & 0xFFFF
        fs2 = Fs2_bits & 0xFFFF
        sign = ((fs1 ^ fs2) >> 15) & 1
        Fd_bits = (fs1 & 0x7FFF) | (sign << 15)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fmin_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fmin_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        Fd_bits = float32_to_bits(min(fs1, fs2))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        Fd_bits = float32_to_bits(min(fs1, fs2))

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fmax_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fmax_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        Fd_bits = float32_to_bits(max(fs1, fs2))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        Fd_bits = float32_to_bits(max(fs1, fs2))

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fminm_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fminm_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Fd_bits = 0x7FC00000
        else:
            Fd_bits = float32_to_bits(min(fs1, fs2))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Fd_bits = 0x7FC00000
        else:
            Fd_bits = float32_to_bits(min(fs1, fs2))

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fmaxm_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fmaxm_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Fd_bits = 0x7FC00000
        else:
            Fd_bits = float32_to_bits(max(fs1, fs2))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Fd_bits = 0x7FC00000
        else:
            Fd_bits = float32_to_bits(max(fs1, fs2))

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fmin_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fmin_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        Fd_bits = float64_to_bits(min(fs1, fs2))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        Fd_bits = float64_to_bits(min(fs1, fs2))

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fmax_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fmax_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        Fd_bits = float64_to_bits(max(fs1, fs2))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        Fd_bits = float64_to_bits(max(fs1, fs2))

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fminm_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fminm_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Fd_bits = 0x7FF8000000000000
        else:
            Fd_bits = float64_to_bits(min(fs1, fs2))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Fd_bits = 0x7FF8000000000000
        else:
            Fd_bits = float64_to_bits(min(fs1, fs2))

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fmaxm_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fmaxm_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Fd_bits = 0x7FF8000000000000
        else:
            Fd_bits = float64_to_bits(max(fs1, fs2))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Fd_bits = 0x7FF8000000000000
        else:
            Fd_bits = float64_to_bits(max(fs1, fs2))

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fmin_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fmin_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        Fd_bits = float16_to_bits(min(fs1, fs2))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        Fd_bits = float16_to_bits(min(fs1, fs2))

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fmax_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fmax_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        Fd_bits = float16_to_bits(max(fs1, fs2))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        Fd_bits = float16_to_bits(max(fs1, fs2))

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fminm_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fminm_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Fd_bits = 0x7E00
        else:
            Fd_bits = float16_to_bits(min(fs1, fs2))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Fd_bits = 0x7E00
        else:
            Fd_bits = float16_to_bits(min(fs1, fs2))

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fmaxm_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fmaxm_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Fd_bits = 0x7E00
        else:
            Fd_bits = float16_to_bits(max(fs1, fs2))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Fd_bits = 0x7E00
        else:
            Fd_bits = float16_to_bits(max(fs1, fs2))

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fcvt_s_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_s_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        Fd_bits = float32_to_bits(float(fs1))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        Fd_bits = float32_to_bits(float(fs1))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_s_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_s_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        Fd_bits = float32_to_bits(float(fs1))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        Fd_bits = float32_to_bits(float(fs1))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fround_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fround_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        import math
        fs1 = bits_to_float32(Fs1_bits)
        if fs1 != fs1:
            Fd_bits = Fs1_bits
        elif fs1 > 0:
            Fd_bits = float32_to_bits(math.floor(fs1 + 0.5))
        else:
            Fd_bits = float32_to_bits(math.ceil(fs1 - 0.5))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        import math
        fs1 = bits_to_float32(Fs1_bits)
        if fs1 != fs1:
            Fd_bits = Fs1_bits
        elif fs1 > 0:
            Fd_bits = float32_to_bits(math.floor(fs1 + 0.5))
        else:
            Fd_bits = float32_to_bits(math.ceil(fs1 - 0.5))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Froundnx_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('froundnx_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        import math
        fs1 = bits_to_float32(Fs1_bits)
        if fs1 != fs1:
            Fd_bits = Fs1_bits
        elif fs1 > 0:
            Fd_bits = float32_to_bits(math.floor(fs1 + 0.5))
        else:
            Fd_bits = float32_to_bits(math.ceil(fs1 - 0.5))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        import math
        fs1 = bits_to_float32(Fs1_bits)
        if fs1 != fs1:
            Fd_bits = Fs1_bits
        elif fs1 > 0:
            Fd_bits = float32_to_bits(math.floor(fs1 + 0.5))
        else:
            Fd_bits = float32_to_bits(math.ceil(fs1 - 0.5))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_d_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_d_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        Fd_bits = float64_to_bits(float(fs1))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        Fd_bits = float64_to_bits(float(fs1))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_d_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_d_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        Fd_bits = float64_to_bits(float(fs1))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        Fd_bits = float64_to_bits(float(fs1))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fround_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fround_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        import math
        fs1 = bits_to_float64(Fs1_bits)
        if fs1 != fs1:
            Fd_bits = Fs1_bits
        elif fs1 > 0:
            Fd_bits = float64_to_bits(math.floor(fs1 + 0.5))
        else:
            Fd_bits = float64_to_bits(math.ceil(fs1 - 0.5))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        import math
        fs1 = bits_to_float64(Fs1_bits)
        if fs1 != fs1:
            Fd_bits = Fs1_bits
        elif fs1 > 0:
            Fd_bits = float64_to_bits(math.floor(fs1 + 0.5))
        else:
            Fd_bits = float64_to_bits(math.ceil(fs1 - 0.5))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Froundnx_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('froundnx_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        import math
        fs1 = bits_to_float64(Fs1_bits)
        if fs1 != fs1:
            Fd_bits = Fs1_bits
        elif fs1 > 0:
            Fd_bits = float64_to_bits(math.floor(fs1 + 0.5))
        else:
            Fd_bits = float64_to_bits(math.ceil(fs1 - 0.5))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        import math
        fs1 = bits_to_float64(Fs1_bits)
        if fs1 != fs1:
            Fd_bits = Fs1_bits
        elif fs1 > 0:
            Fd_bits = float64_to_bits(math.floor(fs1 + 0.5))
        else:
            Fd_bits = float64_to_bits(math.ceil(fs1 - 0.5))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_h_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_h_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        Fd_bits = float16_to_bits(fs1)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        Fd_bits = float16_to_bits(fs1)

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_h_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_h_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        Fd_bits = float16_to_bits(fs1)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        Fd_bits = float16_to_bits(fs1)

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fround_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fround_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        import math
        fs1 = bits_to_float16(Fs1_bits)
        if fs1 != fs1:
            Fd_bits = Fs1_bits & 0xFFFF
        elif fs1 > 0:
            Fd_bits = float16_to_bits(math.floor(fs1 + 0.5))
        else:
            Fd_bits = float16_to_bits(math.ceil(fs1 - 0.5))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        import math
        fs1 = bits_to_float16(Fs1_bits)
        if fs1 != fs1:
            Fd_bits = Fs1_bits & 0xFFFF
        elif fs1 > 0:
            Fd_bits = float16_to_bits(math.floor(fs1 + 0.5))
        else:
            Fd_bits = float16_to_bits(math.ceil(fs1 - 0.5))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Froundnx_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('froundnx_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        import math
        fs1 = bits_to_float16(Fs1_bits)
        if fs1 != fs1:
            Fd_bits = Fs1_bits & 0xFFFF
        elif fs1 > 0:
            Fd_bits = float16_to_bits(math.floor(fs1 + 0.5))
        else:
            Fd_bits = float16_to_bits(math.ceil(fs1 - 0.5))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        import math
        fs1 = bits_to_float16(Fs1_bits)
        if fs1 != fs1:
            Fd_bits = Fs1_bits & 0xFFFF
        elif fs1 > 0:
            Fd_bits = float16_to_bits(math.floor(fs1 + 0.5))
        else:
            Fd_bits = float16_to_bits(math.ceil(fs1 - 0.5))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fsqrt_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatSqrtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fsqrt_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        import math
        fs1 = bits_to_float32(Fs1_bits)
        Fd_bits = float32_to_bits(math.sqrt(fs1))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        import math
        fs1 = bits_to_float32(Fs1_bits)
        Fd_bits = float32_to_bits(math.sqrt(fs1))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fsqrt_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatSqrtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fsqrt_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        import math
        fs1 = bits_to_float64(Fs1_bits)
        Fd_bits = float64_to_bits(math.sqrt(fs1))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        import math
        fs1 = bits_to_float64(Fs1_bits)
        Fd_bits = float64_to_bits(math.sqrt(fs1))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fsqrt_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatSqrtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fsqrt_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        import math
        fs1 = bits_to_float16(Fs1_bits)
        Fd_bits = float16_to_bits(math.sqrt(fs1))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        import math
        fs1 = bits_to_float16(Fs1_bits)
        Fd_bits = float16_to_bits(math.sqrt(fs1))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fle_s(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fle_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 <= fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 <= fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Flt_s(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('flt_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 < fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 < fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Feq_s(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('feq_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 == fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 == fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Fleq_s(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fleq_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 <= fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 <= fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Fltq_s(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fltq_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 < fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        fs2 = bits_to_float32(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 < fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Fle_d(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fle_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 <= fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 <= fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Flt_d(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('flt_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 < fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 < fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Feq_d(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('feq_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 == fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 == fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Fleq_d(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fleq_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 <= fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 <= fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Fltq_d(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fltq_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 < fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        fs2 = bits_to_float64(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 < fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Fle_h(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fle_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 <= fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 <= fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Flt_h(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('flt_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 < fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 < fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Feq_h(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('feq_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 == fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 == fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Fleq_h(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fleq_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 <= fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 <= fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Fltq_h(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCmpOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1', 'FS2']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fltq_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0
        Fs2_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))
        Fs2_bits = xc.get_float_reg(FS2(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 < fs2 else 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0
        Fs2_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        fs2 = bits_to_float16(Fs2_bits)
        if fs1 != fs1 or fs2 != fs2:
            Rd = 0
        else:
            Rd = 1 if fs1 < fs2 else 0

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Fmvp_d_x(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fmvp_d_x', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0
        Rs2 = 0

        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))


        Fd_bits = ((Rs2 & 0xFFFFFFFF) << 32) | (Rs1 & 0xFFFFFFFF)

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = ((Rs2 & 0xFFFFFFFF) << 32) | (Rs1 & 0xFFFFFFFF)

        # Construct and return result dataclass
        return FpuRRResult(result_0=Fd_bits)


class Fcvt_w_s(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_w_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        if fs1 != fs1:
            Rd = 0x7FFFFFFF
        elif fs1 > 0x7FFFFFFF:
            Rd = 0x7FFFFFFF
        elif fs1 < -0x80000000:
            Rd = 0x7FFFFFFF
        else:
            Rd = int(fs1) & 0xFFFFFFFF
            if fs1 >= 0:
                Rd = int(fs1)
            else:
                Rd = int(fs1) & 0xFFFFFFFF

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        if fs1 != fs1:
            Rd = 0x7FFFFFFF
        elif fs1 > 0x7FFFFFFF:
            Rd = 0x7FFFFFFF
        elif fs1 < -0x80000000:
            Rd = 0x7FFFFFFF
        else:
            Rd = int(fs1) & 0xFFFFFFFF
            if fs1 >= 0:
                Rd = int(fs1)
            else:
                Rd = int(fs1) & 0xFFFFFFFF

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fcvt_wu_s(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_wu_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        if fs1 != fs1:
            Rd = 0xFFFFFFFF
        elif fs1 > 0xFFFFFFFF:
            Rd = 0xFFFFFFFF
        elif fs1 < 0:
            Rd = 0
        else:
            Rd = int(fs1) & 0xFFFFFFFF

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        if fs1 != fs1:
            Rd = 0xFFFFFFFF
        elif fs1 > 0xFFFFFFFF:
            Rd = 0xFFFFFFFF
        elif fs1 < 0:
            Rd = 0
        else:
            Rd = int(fs1) & 0xFFFFFFFF

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fcvt_l_s(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_l_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        if fs1 != fs1:
            Rd = 0x7FFFFFFFFFFFFFFF
        elif fs1 > 0x7FFFFFFFFFFFFFFF:
            Rd = 0x7FFFFFFFFFFFFFFF
        elif fs1 < -0x8000000000000000:
            Rd = 0x7FFFFFFFFFFFFFFF
        else:
            Rd = intrvSext(fs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        if fs1 != fs1:
            Rd = 0x7FFFFFFFFFFFFFFF
        elif fs1 > 0x7FFFFFFFFFFFFFFF:
            Rd = 0x7FFFFFFFFFFFFFFF
        elif fs1 < -0x8000000000000000:
            Rd = 0x7FFFFFFFFFFFFFFF
        else:
            Rd = intrvSext(fs1)

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fcvt_lu_s(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_lu_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        if fs1 != fs1:
            Rd = 0xFFFFFFFFFFFFFFFF
        elif fs1 > 0xFFFFFFFFFFFFFFFF:
            Rd = 0xFFFFFFFFFFFFFFFF
        elif fs1 < 0:
            Rd = 0
        else:
            Rd = intrvSext(fs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        if fs1 != fs1:
            Rd = 0xFFFFFFFFFFFFFFFF
        elif fs1 > 0xFFFFFFFFFFFFFFFF:
            Rd = 0xFFFFFFFFFFFFFFFF
        elif fs1 < 0:
            Rd = 0
        else:
            Rd = intrvSext(fs1)

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fcvt_w_d(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_w_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        if fs1 != fs1:
            Rd = 0x7FFFFFFF
        elif fs1 > 0x7FFFFFFF:
            Rd = 0x7FFFFFFF
        elif fs1 < -0x80000000:
            Rd = 0x7FFFFFFF
        else:
            Rd = int(fs1) & 0xFFFFFFFF

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        if fs1 != fs1:
            Rd = 0x7FFFFFFF
        elif fs1 > 0x7FFFFFFF:
            Rd = 0x7FFFFFFF
        elif fs1 < -0x80000000:
            Rd = 0x7FFFFFFF
        else:
            Rd = int(fs1) & 0xFFFFFFFF

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fcvt_wu_d(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_wu_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        if fs1 != fs1:
            Rd = 0xFFFFFFFF
        elif fs1 > 0xFFFFFFFF:
            Rd = 0xFFFFFFFF
        elif fs1 < 0:
            Rd = 0
        else:
            Rd = int(fs1) & 0xFFFFFFFF

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        if fs1 != fs1:
            Rd = 0xFFFFFFFF
        elif fs1 > 0xFFFFFFFF:
            Rd = 0xFFFFFFFF
        elif fs1 < 0:
            Rd = 0
        else:
            Rd = int(fs1) & 0xFFFFFFFF

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fcvt_l_d(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RD', 'FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RR'

    def __init__(self, machInst):
        super().__init__('fcvt_l_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Rd = xc.get_int_reg(RD(self.machInst))
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        if fs1 != fs1:
            Rd = 0x7FFFFFFFFFFFFFFF
        elif fs1 > 0x7FFFFFFFFFFFFFFF:
            Rd = 0x7FFFFFFFFFFFFFFF
        elif fs1 < -0x8000000000000000:
            Rd = 0x7FFFFFFFFFFFFFFF
        else:
            Rd = intrvSext(fs1)
        Rd = Rd

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rd = operands.src_val_0
        Fs1_bits = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        if fs1 != fs1:
            Rd = 0x7FFFFFFFFFFFFFFF
        elif fs1 > 0x7FFFFFFFFFFFFFFF:
            Rd = 0x7FFFFFFFFFFFFFFF
        elif fs1 < -0x8000000000000000:
            Rd = 0x7FFFFFFFFFFFFFFF
        else:
            Rd = intrvSext(fs1)
        Rd = Rd

        # Construct and return result dataclass
        return FpuRRResult(result_0=Rd)


class Fcvt_lu_d(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_lu_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        if fs1 != fs1:
            Rd = 0xFFFFFFFFFFFFFFFF
        elif fs1 > 0xFFFFFFFFFFFFFFFF:
            Rd = 0xFFFFFFFFFFFFFFFF
        elif fs1 < 0:
            Rd = 0
        else:
            Rd = intrvSext(fs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        if fs1 != fs1:
            Rd = 0xFFFFFFFFFFFFFFFF
        elif fs1 > 0xFFFFFFFFFFFFFFFF:
            Rd = 0xFFFFFFFFFFFFFFFF
        elif fs1 < 0:
            Rd = 0
        else:
            Rd = intrvSext(fs1)

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fcvtmod_w_d(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvtmod_w_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        if fs1 != fs1:
            Rd = 0x7FFFFFFF
        elif fs1 > 0x7FFFFFFF:
            Rd = 0x7FFFFFFF
        elif fs1 < -0x80000000:
            Rd = 0x7FFFFFFF
        else:
            Rd = int(fs1) & 0xFFFFFFFF

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        if fs1 != fs1:
            Rd = 0x7FFFFFFF
        elif fs1 > 0x7FFFFFFF:
            Rd = 0x7FFFFFFF
        elif fs1 < -0x80000000:
            Rd = 0x7FFFFFFF
        else:
            Rd = int(fs1) & 0xFFFFFFFF

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fcvt_w_h(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_w_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        if fs1 != fs1:
            Rd = 0x7FFFFFFF
        elif fs1 > 0x7FFFFFFF:
            Rd = 0x7FFFFFFF
        elif fs1 < -0x80000000:
            Rd = 0x7FFFFFFF
        else:
            Rd = int(fs1) & 0xFFFFFFFF

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        if fs1 != fs1:
            Rd = 0x7FFFFFFF
        elif fs1 > 0x7FFFFFFF:
            Rd = 0x7FFFFFFF
        elif fs1 < -0x80000000:
            Rd = 0x7FFFFFFF
        else:
            Rd = int(fs1) & 0xFFFFFFFF

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fcvt_wu_h(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_wu_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        if fs1 != fs1:
            Rd = 0xFFFFFFFF
        elif fs1 > 0xFFFFFFFF:
            Rd = 0xFFFFFFFF
        elif fs1 < 0:
            Rd = 0
        else:
            Rd = int(fs1) & 0xFFFFFFFF

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        if fs1 != fs1:
            Rd = 0xFFFFFFFF
        elif fs1 > 0xFFFFFFFF:
            Rd = 0xFFFFFFFF
        elif fs1 < 0:
            Rd = 0
        else:
            Rd = int(fs1) & 0xFFFFFFFF

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fcvt_l_h(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_l_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        if fs1 != fs1:
            Rd = 0x7FFFFFFFFFFFFFFF
        elif fs1 > 0x7FFFFFFFFFFFFFFF:
            Rd = 0x7FFFFFFFFFFFFFFF
        elif fs1 < -0x8000000000000000:
            Rd = 0x7FFFFFFFFFFFFFFF
        else:
            Rd = intrvSext(fs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        if fs1 != fs1:
            Rd = 0x7FFFFFFFFFFFFFFF
        elif fs1 > 0x7FFFFFFFFFFFFFFF:
            Rd = 0x7FFFFFFFFFFFFFFF
        elif fs1 < -0x8000000000000000:
            Rd = 0x7FFFFFFFFFFFFFFF
        else:
            Rd = intrvSext(fs1)

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fcvt_lu_h(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_lu_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        if fs1 != fs1:
            Rd = 0xFFFFFFFFFFFFFFFF
        elif fs1 > 0xFFFFFFFFFFFFFFFF:
            Rd = 0xFFFFFFFFFFFFFFFF
        elif fs1 < 0:
            Rd = 0
        else:
            Rd = intrvSext(fs1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        if fs1 != fs1:
            Rd = 0xFFFFFFFFFFFFFFFF
        elif fs1 > 0xFFFFFFFFFFFFFFFF:
            Rd = 0xFFFFFFFFFFFFFFFF
        elif fs1 < 0:
            Rd = 0
        else:
            Rd = intrvSext(fs1)

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fcvt_s_w(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_s_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))


        Fd_bits = float32_to_bits(float(Rs1))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = float32_to_bits(float(Rs1))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_s_wu(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_s_wu', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))


        Fd_bits = float32_to_bits(float(Rs1 & 0xFFFFFFFF))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = float32_to_bits(float(Rs1 & 0xFFFFFFFF))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_s_l(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_s_l', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))


        Fd_bits = float32_to_bits(float(Rs1))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = float32_to_bits(float(Rs1))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_s_lu(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_s_lu', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))


        Fd_bits = float32_to_bits(float(Rs1 & 0xFFFFFFFFFFFFFFFF))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = float32_to_bits(float(Rs1 & 0xFFFFFFFFFFFFFFFF))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_d_w(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_d_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))


        Fd_bits = float64_to_bits(float(Rs1))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = float64_to_bits(float(Rs1))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_d_wu(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_d_wu', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))


        Fd_bits = float64_to_bits(float(Rs1 & 0xFFFFFFFF))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = float64_to_bits(float(Rs1 & 0xFFFFFFFF))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_d_l(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_d_l', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))


        Fd_bits = float64_to_bits(float(Rs1))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = float64_to_bits(float(Rs1))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_d_lu(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_d_lu', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))


        Fd_bits = float64_to_bits(float(Rs1 & 0xFFFFFFFFFFFFFFFF))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = float64_to_bits(float(Rs1 & 0xFFFFFFFFFFFFFFFF))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_h_w(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_h_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = signed_word(xc.get_int_reg(RS1(self.machInst)))


        Fd_bits = float16_to_bits(float(Rs1))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = float16_to_bits(float(Rs1))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_h_wu(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_h_wu', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))


        Fd_bits = float16_to_bits(float(Rs1 & 0xFFFFFFFF))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = float16_to_bits(float(Rs1 & 0xFFFFFFFF))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_h_l(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_h_l', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))


        Fd_bits = float16_to_bits(float(Rs1))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = float16_to_bits(float(Rs1))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fcvt_h_lu(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fcvt_h_lu', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))


        Fd_bits = float16_to_bits(float(Rs1 & 0xFFFFFFFFFFFFFFFF))

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = float16_to_bits(float(Rs1 & 0xFFFFFFFFFFFFFFFF))

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fmv_x_w(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fmv_x_w', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        result = Fs1_bits & 0xFFFFFFFF
        if (result & 0x80000000) != 0:
            result |= 0xFFFFFFFF00000000
        Rd = result

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        result = Fs1_bits & 0xFFFFFFFF
        if (result & 0x80000000) != 0:
            result |= 0xFFFFFFFF00000000
        Rd = result

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fclass_s(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatMiscOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fclass_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float32(Fs1_bits)
        b = Fs1_bits & 0xFFFFFFFF
        sign = (b >> 31) & 1
        exp = (b >> 23) & 0xFF
        frac = b & 0x7FFFFF
        if exp == 0xFF and frac != 0:
            if frac & 0x400000:
                Rd = 1 << 9
            else:
                Rd = 1 << 8
        elif sign == 1 and exp == 0xFF and frac == 0:
            Rd = 1 << 0
        elif sign == 1 and exp == 0 and frac == 0:
            Rd = 1 << 3
        elif sign == 1 and exp == 0 and frac != 0:
            Rd = 1 << 2
        elif sign == 1 and exp != 0 and exp != 0xFF:
            Rd = 1 << 1
        elif sign == 0 and exp == 0 and frac == 0:
            Rd = 1 << 4
        elif sign == 0 and exp == 0 and frac != 0:
            Rd = 1 << 5
        elif sign == 0 and exp != 0 and exp != 0xFF:
            Rd = 1 << 6
        elif sign == 0 and exp == 0xFF and frac == 0:
            Rd = 1 << 7
        else:
            Rd = 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float32(Fs1_bits)
        b = Fs1_bits & 0xFFFFFFFF
        sign = (b >> 31) & 1
        exp = (b >> 23) & 0xFF
        frac = b & 0x7FFFFF
        if exp == 0xFF and frac != 0:
            if frac & 0x400000:
                Rd = 1 << 9
            else:
                Rd = 1 << 8
        elif sign == 1 and exp == 0xFF and frac == 0:
            Rd = 1 << 0
        elif sign == 1 and exp == 0 and frac == 0:
            Rd = 1 << 3
        elif sign == 1 and exp == 0 and frac != 0:
            Rd = 1 << 2
        elif sign == 1 and exp != 0 and exp != 0xFF:
            Rd = 1 << 1
        elif sign == 0 and exp == 0 and frac == 0:
            Rd = 1 << 4
        elif sign == 0 and exp == 0 and frac != 0:
            Rd = 1 << 5
        elif sign == 0 and exp != 0 and exp != 0xFF:
            Rd = 1 << 6
        elif sign == 0 and exp == 0xFF and frac == 0:
            Rd = 1 << 7
        else:
            Rd = 0

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fmv_x_d(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fmv_x_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        Rd = Fs1_bits

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = Fs1_bits

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fmvh_x_d(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fmvh_x_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        Rd = sext(Fs1_bits >> 32, 32)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Rd = sext(Fs1_bits >> 32, 32)

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fclass_d(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatMiscOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fclass_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float64(Fs1_bits)
        b = Fs1_bits & 0xFFFFFFFFFFFFFFFF
        sign = (b >> 63) & 1
        exp = (b >> 52) & 0x7FF
        frac = b & 0xFFFFFFFFFFFFF
        if exp == 0x7FF and frac != 0:
            if frac & 0x8000000000000:
                Rd = 1 << 9
            else:
                Rd = 1 << 8
        elif sign == 1 and exp == 0x7FF and frac == 0:
            Rd = 1 << 0
        elif sign == 1 and exp == 0 and frac == 0:
            Rd = 1 << 3
        elif sign == 1 and exp == 0 and frac != 0:
            Rd = 1 << 2
        elif sign == 1 and exp != 0 and exp != 0x7FF:
            Rd = 1 << 1
        elif sign == 0 and exp == 0 and frac == 0:
            Rd = 1 << 4
        elif sign == 0 and exp == 0 and frac != 0:
            Rd = 1 << 5
        elif sign == 0 and exp != 0 and exp != 0x7FF:
            Rd = 1 << 6
        elif sign == 0 and exp == 0x7FF and frac == 0:
            Rd = 1 << 7
        else:
            Rd = 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float64(Fs1_bits)
        b = Fs1_bits & 0xFFFFFFFFFFFFFFFF
        sign = (b >> 63) & 1
        exp = (b >> 52) & 0x7FF
        frac = b & 0xFFFFFFFFFFFFF
        if exp == 0x7FF and frac != 0:
            if frac & 0x8000000000000:
                Rd = 1 << 9
            else:
                Rd = 1 << 8
        elif sign == 1 and exp == 0x7FF and frac == 0:
            Rd = 1 << 0
        elif sign == 1 and exp == 0 and frac == 0:
            Rd = 1 << 3
        elif sign == 1 and exp == 0 and frac != 0:
            Rd = 1 << 2
        elif sign == 1 and exp != 0 and exp != 0x7FF:
            Rd = 1 << 1
        elif sign == 0 and exp == 0 and frac == 0:
            Rd = 1 << 4
        elif sign == 0 and exp == 0 and frac != 0:
            Rd = 1 << 5
        elif sign == 0 and exp != 0 and exp != 0x7FF:
            Rd = 1 << 6
        elif sign == 0 and exp == 0x7FF and frac == 0:
            Rd = 1 << 7
        else:
            Rd = 0

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fmv_x_h(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fmv_x_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        result = Fs1_bits & 0xFFFF
        if result & 0x8000:
            result |= 0xFFFFFFFFFFFF0000
        Rd = result

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        result = Fs1_bits & 0xFFFF
        if result & 0x8000:
            result |= 0xFFFFFFFFFFFF0000
        Rd = result

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fclass_h(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatMiscOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['FS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fclass_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Rd = 0
        Fs1_bits = 0

        # Read source operands
        Fs1_bits = xc.get_float_reg(FS1(self.machInst))


        fs1 = bits_to_float16(Fs1_bits)
        b = Fs1_bits & 0xFFFF
        sign = (b >> 15) & 1
        exp = (b >> 10) & 0x1F
        frac = b & 0x3FF
        if exp == 0x1F and frac != 0:
            if frac & 0x200:
                Rd = 1 << 9
            else:
                Rd = 1 << 8
        elif sign == 1 and exp == 0x1F and frac == 0:
            Rd = 1 << 0
        elif sign == 1 and exp == 0 and frac == 0:
            Rd = 1 << 3
        elif sign == 1 and exp == 0 and frac != 0:
            Rd = 1 << 2
        elif sign == 1 and exp != 0 and exp != 0x1F:
            Rd = 1 << 1
        elif sign == 0 and exp == 0 and frac == 0:
            Rd = 1 << 4
        elif sign == 0 and exp == 0 and frac != 0:
            Rd = 1 << 5
        elif sign == 0 and exp != 0 and exp != 0x1F:
            Rd = 1 << 6
        elif sign == 0 and exp == 0x1F and frac == 0:
            Rd = 1 << 7
        else:
            Rd = 0

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Fs1_bits = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        fs1 = bits_to_float16(Fs1_bits)
        b = Fs1_bits & 0xFFFF
        sign = (b >> 15) & 1
        exp = (b >> 10) & 0x1F
        frac = b & 0x3FF
        if exp == 0x1F and frac != 0:
            if frac & 0x200:
                Rd = 1 << 9
            else:
                Rd = 1 << 8
        elif sign == 1 and exp == 0x1F and frac == 0:
            Rd = 1 << 0
        elif sign == 1 and exp == 0 and frac == 0:
            Rd = 1 << 3
        elif sign == 1 and exp == 0 and frac != 0:
            Rd = 1 << 2
        elif sign == 1 and exp != 0 and exp != 0x1F:
            Rd = 1 << 1
        elif sign == 0 and exp == 0 and frac == 0:
            Rd = 1 << 4
        elif sign == 0 and exp == 0 and frac != 0:
            Rd = 1 << 5
        elif sign == 0 and exp != 0 and exp != 0x1F:
            Rd = 1 << 6
        elif sign == 0 and exp == 0x1F and frac == 0:
            Rd = 1 << 7
        else:
            Rd = 0

        # Construct and return result dataclass
        return FpuRIResult(result_0=Rd)


class Fmv_w_x(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fmv_w_x', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))


        Fd_bits = Rs1 & 0xFFFFFFFF

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = Rs1 & 0xFFFFFFFF

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fli_s(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fli_s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0

        # Read source operands


        imm = [
            0xbf800000,
            0x00800000,
            0x37800000,
            0x38000000,
            0x3b800000,
            0x3c000000,
            0x3d800000,
            0x3e000000,
            0x3e800000,
            0x3ea00000,
            0x3ec00000,
            0x3ee00000,
            0x3f000000,
            0x3f200000,
            0x3f400000,
            0x3f600000,
            0x3f800000,
            0x3fa00000,
            0x3fc00000,
            0x3fe00000,
            0x40000000,
            0x40200000,
            0x40400000,
            0x40800000,
            0x41000000,
            0x41800000,
            0x43000000,
            0x43800000,
            0x47000000,
            0x47800000,
            0x7f800000,
            0x7FC00000
        ]
        Fd_bits = imm[RS1(self.machInst)] & 0xFFFFFFFF

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        imm = [
            0xbf800000,
            0x00800000,
            0x37800000,
            0x38000000,
            0x3b800000,
            0x3c000000,
            0x3d800000,
            0x3e000000,
            0x3e800000,
            0x3ea00000,
            0x3ec00000,
            0x3ee00000,
            0x3f000000,
            0x3f200000,
            0x3f400000,
            0x3f600000,
            0x3f800000,
            0x3fa00000,
            0x3fc00000,
            0x3fe00000,
            0x40000000,
            0x40200000,
            0x40400000,
            0x40800000,
            0x41000000,
            0x41800000,
            0x43000000,
            0x43800000,
            0x47000000,
            0x47800000,
            0x7f800000,
            0x7FC00000
        ]
        Fd_bits = imm[RS1(self.machInst)] & 0xFFFFFFFF

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fmv_d_x(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fmv_d_x', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))


        Fd_bits = Rs1 & 0xFFFFFFFFFFFFFFFF

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = Rs1 & 0xFFFFFFFFFFFFFFFF

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fli_d(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fli_d', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0

        # Read source operands


        imm = [
            0xbff0000000000000,
            0x0010000000000000,
            0x3ef0000000000000,
            0x3f00000000000000,
            0x3f70000000000000,
            0x3f80000000000000,
            0x3fb0000000000000,
            0x3fc0000000000000,
            0x3fd0000000000000,
            0x3fd4000000000000,
            0x3fd8000000000000,
            0x3fdc000000000000,
            0x3fe0000000000000,
            0x3fe4000000000000,
            0x3fe8000000000000,
            0x3fec000000000000,
            0x3ff0000000000000,
            0x3ff4000000000000,
            0x3ff8000000000000,
            0x3ffc000000000000,
            0x4000000000000000,
            0x4004000000000000,
            0x4008000000000000,
            0x4010000000000000,
            0x4020000000000000,
            0x4030000000000000,
            0x4060000000000000,
            0x4070000000000000,
            0x40e0000000000000,
            0x40f0000000000000,
            0x7ff0000000000000,
            0x7FF8000000000000
        ]
        Fd_bits = imm[RS1(self.machInst)] & 0xFFFFFFFFFFFFFFFF

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        imm = [
            0xbff0000000000000,
            0x0010000000000000,
            0x3ef0000000000000,
            0x3f00000000000000,
            0x3f70000000000000,
            0x3f80000000000000,
            0x3fb0000000000000,
            0x3fc0000000000000,
            0x3fd0000000000000,
            0x3fd4000000000000,
            0x3fd8000000000000,
            0x3fdc000000000000,
            0x3fe0000000000000,
            0x3fe4000000000000,
            0x3fe8000000000000,
            0x3fec000000000000,
            0x3ff0000000000000,
            0x3ff4000000000000,
            0x3ff8000000000000,
            0x3ffc000000000000,
            0x4000000000000000,
            0x4004000000000000,
            0x4008000000000000,
            0x4010000000000000,
            0x4020000000000000,
            0x4030000000000000,
            0x4060000000000000,
            0x4070000000000000,
            0x40e0000000000000,
            0x40f0000000000000,
            0x7ff0000000000000,
            0x7FF8000000000000
        ]
        Fd_bits = imm[RS1(self.machInst)] & 0xFFFFFFFFFFFFFFFF

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fmv_h_x(Instruction):
    # Instruction flags
    IsFloating = True
    IsInteger = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fmv_h_x', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0
        Rs1 = 0

        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))


        Fd_bits = Rs1 & 0xFFFF

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        Fd_bits = Rs1 & 0xFFFF

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Fli_h(Instruction):
    # Instruction flags
    IsFloating = True
    # Operation class
    opClass = 'FloatCvtOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['FD']
    # Instruction category
    category = 'FPU_RI'

    def __init__(self, machInst):
        super().__init__('fli_h', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
        Fd_bits = 0

        # Read source operands


        imm = [
            0xbc00,
            0x0400,
            0x0100,
            0x0200,
            0x1c00,
            0x2000,
            0x2c00,
            0x3000,
            0x3400,
            0x3500,
            0x3600,
            0x3700,
            0x3800,
            0x3900,
            0x3a00,
            0x3b00,
            0x3c00,
            0x3d00,
            0x3e00,
            0x3f00,
            0x4000,
            0x4100,
            0x4200,
            0x4400,
            0x4800,
            0x4c00,
            0x5800,
            0x5c00,
            0x7800,
            0x7c00,
            0x7c00,
            0x7E00
        ]
        Fd_bits = imm[RS1(self.machInst)] & 0xFFFF

        # Write destination operands
        xc.set_float_reg(FD(self.machInst), Fd_bits)

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        imm = [
            0xbc00,
            0x0400,
            0x0100,
            0x0200,
            0x1c00,
            0x2000,
            0x2c00,
            0x3000,
            0x3400,
            0x3500,
            0x3600,
            0x3700,
            0x3800,
            0x3900,
            0x3a00,
            0x3b00,
            0x3c00,
            0x3d00,
            0x3e00,
            0x3f00,
            0x4000,
            0x4100,
            0x4200,
            0x4400,
            0x4800,
            0x4c00,
            0x5800,
            0x5c00,
            0x7800,
            0x7c00,
            0x7c00,
            0x7E00
        ]
        Fd_bits = imm[RS1(self.machInst)] & 0xFFFF

        # Construct and return result dataclass
        return FpuRIResult(result_0=Fd_bits)


class Vadd_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vadd_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector add VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val + vs1_val) & ((1 << sew) - 1)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vandn_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vandn_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector AND-NOT VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val & (~vs1_val & mask)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vsub_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsub_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector subtract VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val - vs1_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vminu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vminu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unsigned min VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val if vs2_val < vs1_val else vs1_val
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmin_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmin_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector signed min VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            # Sign extend
            sign_bit = 1 << (sew - 1)
            vs1_signed = vs1_val - (2 * sign_bit if vs1_val & sign_bit else 0)
            vs2_signed = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result_val = vs2_signed if vs2_signed < vs1_signed else vs1_signed
            xc.write_vec_element(vd, i, sew, result_val & ((1 << sew) - 1))

        return None


class Vmaxu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmaxu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unsigned max VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val if vs2_val > vs1_val else vs1_val
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmax_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmax_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector signed max VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            # Sign extend
            sign_bit = 1 << (sew - 1)
            vs1_signed = vs1_val - (2 * sign_bit if vs1_val & sign_bit else 0)
            vs2_signed = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result_val = vs2_signed if vs2_signed > vs1_signed else vs1_signed
            xc.write_vec_element(vd, i, sew, result_val & ((1 << sew) - 1))

        return None


class Vand_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vand_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector AND VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val & vs1_val
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vor_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vor_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector OR VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val | vs1_val
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vxor_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vxor_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector XOR VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val ^ vs1_val
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vrgather_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vrgather_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector gather VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        vlmax = get_vlmax(vtype, 128)
        for i in range(vl):
            idx = xc.read_vec_element(vs1, i, sew)
            if idx >= vlmax:
                xc.write_vec_element(vd, i, sew, 0)
            else:
                val = xc.read_vec_element(vs2, idx, sew)
                xc.write_vec_element(vd, i, sew, val)

        return None


class Vrgatherei16_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vrgatherei16_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector gather ei16 VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        vlmax = get_vlmax(vtype, 128)
        for i in range(vl):
            idx = xc.read_vec_element(vs1, i, 16)
            if idx >= vlmax:
                xc.write_vec_element(vd, i, sew, 0)
            else:
                val = xc.read_vec_element(vs2, idx, sew)
                xc.write_vec_element(vd, i, sew, val)

        return None


class Vadc_vvm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vadc_vvm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector add with carry VVM
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            # Get mask bit from v0
            v0_val = xc.read_vec_element(0, i, 1)
            result = (vs2_val + vs1_val + v0_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vsbc_vvm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsbc_vvm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector subtract with borrow VVM
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            v0_val = xc.read_vec_element(0, i, 1)
            result = (vs2_val - vs1_val - v0_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vror_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vror_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector rotate right VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            shamt = vs1_val & (sew - 1)
            result = ((vs2_val >> shamt) | (vs2_val << (sew - shamt))) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vrol_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vrol_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector rotate left VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            shamt = vs1_val & (sew - 1)
            result = ((vs2_val << shamt) | (vs2_val >> (sew - shamt))) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmerge_vvm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmerge_vvm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector merge VVM
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            v0_mask = xc.read_vec_element(0, i, 1)
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs1_val if v0_mask else vs2_val
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmv_v_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmv_v_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector move V->V
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            xc.write_vec_element(vd, i, sew, vs1_val)

        return None


class Vsaddu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsaddu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating add unsigned VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val + vs1_val
            if result > mask:
                result = mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vsadd_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsadd_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating add signed VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        max_val = sign_bit - 1
        min_val = -sign_bit
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs1_s = vs1_val - (2 * sign_bit if vs1_val & sign_bit else 0)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = vs2_s + vs1_s
            if result > max_val:
                result = max_val
            elif result < min_val:
                result = min_val
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vssubu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssubu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating subtract unsigned VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val - vs1_val
            if result < 0:
                result = 0
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vssub_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssub_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating subtract signed VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        max_val = sign_bit - 1
        min_val = -sign_bit
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs1_s = vs1_val - (2 * sign_bit if vs1_val & sign_bit else 0)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = vs2_s - vs1_s
            if result > max_val:
                result = max_val
            elif result < min_val:
                result = min_val
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vsmul_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsmul_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating multiply VV (simplified)
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        max_val = sign_bit - 1
        min_val = -sign_bit
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs1_s = vs1_val - (2 * sign_bit if vs1_val & sign_bit else 0)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = vs2_s * vs1_s
            # Saturate
            if result > max_val:
                result = max_val
            elif result < min_val:
                result = min_val
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vsll_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsll_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector shift left logical VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            shamt = vs1_val & (sew - 1)
            result = (vs2_val << shamt) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vsrl_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsrl_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector shift right logical VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            shamt = vs1_val & (sew - 1)
            result = vs2_val >> shamt
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vsra_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsra_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector shift right arithmetic VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            shamt = vs1_val & (sew - 1)
            vs2_signed = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = vs2_signed >> shamt
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vssrl_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssrl_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating shift right logical VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            shamt = vs1_val & (sew - 1)
            # Simple rounding shift (no vxrm for now)
            result = (vs2_val >> shamt) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vssra_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssra_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating shift right arithmetic VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            shamt = vs1_val & (sew - 1)
            # Sign extend, shift, then mask
            vs2_signed = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = vs2_signed >> shamt
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vwredsumu_vs(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwredsumu_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening reduction unsigned sum
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        result = xc.read_vec_element(vs1, 0, sew * 2)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = result + vs2_val
        xc.write_vec_element(vd, 0, sew * 2, result)

        return None


class Vwredsum_vs(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwredsum_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening reduction signed sum
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        result = xc.read_vec_element(vs1, 0, sew * 2)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_signed = sext(vs2_val, sew)
            result = result + vs2_signed
        xc.write_vec_element(vd, 0, sew * 2, result)

        return None


class Vmadc_vvm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmadc_vvm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask add with carry VVM
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            v0_bit = xc.read_vec_element(0, i, 1)
            carry = 1 if (vs2_val + vs1_val + v0_bit) > mask else 0
            xc.write_vec_element(vd, i, 1, carry)

        return None


class Vmadc_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmadc_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask add with carry VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            carry = 1 if (vs2_val + vs1_val) > mask else 0
            xc.write_vec_element(vd, i, 1, carry)

        return None


class Vmsbc_vvm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsbc_vvm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask subtract with borrow VVM
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            v0_bit = xc.read_vec_element(0, i, 1)
            borrow = 1 if vs2_val < (vs1_val + v0_bit) else 0
            xc.write_vec_element(vd, i, 1, borrow)

        return None


class Vmsbc_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsbc_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask subtract with borrow VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            borrow = 1 if vs2_val < vs1_val else 0
            xc.write_vec_element(vd, i, 1, borrow)

        return None


class Vmseq_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmseq_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if equal VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            bit_val = 1 if vs2_val == vs1_val else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsne_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsne_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if not equal VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            bit_val = 1 if vs2_val != vs1_val else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsltu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsltu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if less than unsigned VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            bit_val = 1 if vs2_val < vs1_val else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmslt_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmslt_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if less than signed VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs1_s = vs1_val - (2 * sign_bit if vs1_val & sign_bit else 0)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            bit_val = 1 if vs2_s < vs1_s else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsleu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsleu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if less than or equal unsigned VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            bit_val = 1 if vs2_val <= vs1_val else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsle_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsle_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if less than or equal signed VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs1_s = vs1_val - (2 * sign_bit if vs1_val & sign_bit else 0)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            bit_val = 1 if vs2_s <= vs1_s else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vnsrl_wv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnsrl_wv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing shift right logical WV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            vs1_val = xc.read_vec_element(vs1, i, sew)
            shift = vs1_val & ((sew * 2) - 1)
            result = (vs2_val >> shift) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vnsra_wv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnsra_wv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing shift right arithmetic WV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew * 2 - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            vs1_val = xc.read_vec_element(vs1, i, sew)
            shift = vs1_val & ((sew * 2) - 1)
            # Sign extend vs2_val from 2*sew bits
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << (sew * 2))
            result = (vs2_val >> shift) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vnclipu_wv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnclipu_wv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing unsigned clip WV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            vs1_val = xc.read_vec_element(vs1, i, sew)
            shift = vs1_val & ((sew * 2) - 1)
            # Rounding: add 0.5 before shift
            round_add = 1 << (shift - 1) if shift > 0 else 0
            res = (vs2_val + round_add) >> shift
            if res > mask:
                res = mask
            xc.write_vec_element(vd, i, sew, res)

        return None


class Vnclip_wv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnclip_wv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing signed clip WV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew * 2 - 1)
        max_val = mask >> 1
        min_val = -(max_val + 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            vs1_val = xc.read_vec_element(vs1, i, sew)
            shift = vs1_val & ((sew * 2) - 1)
            # Sign extend vs2_val from 2*sew bits
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << (sew * 2))
            # Rounding: add 0.5 before shift
            round_add = 1 << (shift - 1) if shift > 0 else 0
            res = (vs2_val + round_add) >> shift
            if res > max_val:
                res = max_val
            elif res < min_val:
                res = min_val
            xc.write_vec_element(vd, i, sew, res & mask)

        return None


class Vwsll_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwsll_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening shift left logical VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs1_val = xc.read_vec_element(vs1, i, sew)
            shift = vs1_val & ((sew * 2) - 1)
            result = (vs2_val << shift) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vfadd_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfadd_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float add VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            result = float_to_bits(f1 + f2, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfsub_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfsub_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float sub VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            result = float_to_bits(f1 - f2, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfmin_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmin_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float min VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            result = float_to_bits(min(f1, f2), sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfmax_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmax_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float max VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            result = float_to_bits(max(f1, f2), sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfsgnj_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfsgnj_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float sign inject VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            result = float_to_bits(abs(f1) * (1 if f2 >= 0 else -1), sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfsgnjn_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfsgnjn_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float sign inject negate VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            result = float_to_bits(abs(f1) * (-1 if f2 >= 0 else 1), sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfsgnjx_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfsgnjx_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float sign inject xor VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            sign = 1 if (f1 >= 0) == (f2 >= 0) else -1
            result = float_to_bits(abs(f1) * sign, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfredusum_vs(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfredusum_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float reduction unordered sum
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        result = bits_to_float(xc.read_vec_element(vs1, 0, sew), sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            result = result + fval
        xc.write_vec_element(vd, 0, sew, float_to_bits(result, sew))

        return None


class Vfredosum_vs(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfredosum_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float reduction ordered sum
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        result = bits_to_float(xc.read_vec_element(vs1, 0, sew), sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            result = result + fval
        xc.write_vec_element(vd, 0, sew, float_to_bits(result, sew))

        return None


class Vfredmin_vs(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfredmin_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float reduction min
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        result = bits_to_float(xc.read_vec_element(vs1, 0, sew), sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            if fval < result:
                result = fval
        xc.write_vec_element(vd, 0, sew, float_to_bits(result, sew))

        return None


class Vfredmax_vs(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfredmax_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float reduction max
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        result = bits_to_float(xc.read_vec_element(vs1, 0, sew), sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            if fval > result:
                result = fval
        xc.write_vec_element(vd, 0, sew, float_to_bits(result, sew))

        return None


class Vfmv_f_s(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmv_f_s', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float move from scalar
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        val = xc.read_vec_element(vs2, 0, sew)
        xc.set_float_reg(vd, val)

        return None


class Vfcvt_xu_f_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfcvt_xu_f_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float to unsigned int convert
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            ival = int(fval)
            if ival < 0:
                ival = 0
            mask = (1 << sew) - 1
            xc.write_vec_element(vd, i, sew, ival & mask)

        return None


class Vfcvt_x_f_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfcvt_x_f_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float to signed int convert
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            ival = int(fval)
            mask = (1 << sew) - 1
            if ival & (1 << (sew - 1)):
                ival = ival - (1 << sew)
            xc.write_vec_element(vd, i, sew, ival & mask)

        return None


class Vfcvt_f_xu_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfcvt_f_xu_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unsigned int to float convert
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = float(vs2_val)
            result = float_to_bits(fval, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfcvt_f_x_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfcvt_f_x_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector signed int to float convert
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs2_val & (1 << (sew - 1)):
                vs2_val = vs2_val - (1 << sew)
            fval = float(vs2_val)
            result = float_to_bits(fval, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfcvt_rtz_xu_f_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfcvt_rtz_xu_f_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float to unsigned int convert round-to-zero
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            ival = int(fval)
            if ival < 0:
                ival = 0
            mask = (1 << sew) - 1
            xc.write_vec_element(vd, i, sew, ival & mask)

        return None


class Vfcvt_rtz_x_f_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfcvt_rtz_x_f_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float to signed int convert round-to-zero
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            ival = int(fval)
            mask = (1 << sew) - 1
            if ival & (1 << (sew - 1)):
                ival = ival - (1 << sew)
            xc.write_vec_element(vd, i, sew, ival & mask)

        return None


class Vfwcvt_xu_f_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwcvt_xu_f_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening float to unsigned int convert
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            ival = int(fval)
            if ival < 0:
                ival = 0
            mask = (1 << dsew) - 1
            xc.write_vec_element(vd, i, dsew, ival & mask)

        return None


class Vfwcvt_x_f_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwcvt_x_f_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening float to signed int convert
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            ival = int(fval)
            mask = (1 << dsew) - 1
            if ival & (1 << (dsew - 1)):
                ival = ival - (1 << dsew)
            xc.write_vec_element(vd, i, dsew, ival & mask)

        return None


class Vfwcvt_f_xu_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwcvt_f_xu_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening unsigned int to float convert
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = float(vs2_val)
            result = float_to_bits(fval, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwcvt_f_x_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwcvt_f_x_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed int to float convert
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs2_val & (1 << (sew - 1)):
                vs2_val = vs2_val - (1 << sew)
            fval = float(vs2_val)
            result = float_to_bits(fval, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwcvt_f_f_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwcvt_f_f_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening float to float convert
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            result = float_to_bits(fval, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwcvt_rtz_xu_f_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwcvt_rtz_xu_f_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening float to unsigned int convert RTZ
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            ival = int(fval)
            if ival < 0:
                ival = 0
            mask = (1 << dsew) - 1
            xc.write_vec_element(vd, i, dsew, ival & mask)

        return None


class Vfwcvt_rtz_x_f_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwcvt_rtz_x_f_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening float to signed int convert RTZ
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            ival = int(fval)
            mask = (1 << dsew) - 1
            if ival & (1 << (dsew - 1)):
                ival = ival - (1 << dsew)
            xc.write_vec_element(vd, i, dsew, ival & mask)

        return None


class Vfncvt_xu_f_w(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfncvt_xu_f_w', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing float to unsigned int convert
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, dsew)
            fval = bits_to_float(vs2_val, dsew)
            ival = int(fval)
            if ival < 0:
                ival = 0
            mask = (1 << sew) - 1
            xc.write_vec_element(vd, i, sew, ival & mask)

        return None


class Vfncvt_x_f_w(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfncvt_x_f_w', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing float to signed int convert
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, dsew)
            fval = bits_to_float(vs2_val, dsew)
            ival = int(fval)
            mask = (1 << sew) - 1
            if ival & (1 << (sew - 1)):
                ival = ival - (1 << sew)
            xc.write_vec_element(vd, i, sew, ival & mask)

        return None


class Vfncvt_f_xu_w(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfncvt_f_xu_w', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing unsigned int to float convert
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, dsew)
            fval = float(vs2_val)
            result = float_to_bits(fval, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfncvt_f_x_w(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfncvt_f_x_w', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing signed int to float convert
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, dsew)
            if vs2_val & (1 << (dsew - 1)):
                vs2_val = vs2_val - (1 << dsew)
            fval = float(vs2_val)
            result = float_to_bits(fval, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfncvt_f_f_w(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfncvt_f_f_w', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing float to float convert
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, dsew)
            fval = bits_to_float(vs2_val, dsew)
            result = float_to_bits(fval, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfncvt_rod_f_f_w(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfncvt_rod_f_f_w', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing float to float convert (rod)
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, dsew)
            fval = bits_to_float(vs2_val, dsew)
            result = float_to_bits(fval, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfncvt_rtz_xu_f_w(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfncvt_rtz_xu_f_w', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing float to unsigned int convert RTZ
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, dsew)
            fval = bits_to_float(vs2_val, dsew)
            ival = int(fval)
            if ival < 0:
                ival = 0
            mask = (1 << sew) - 1
            xc.write_vec_element(vd, i, sew, ival & mask)

        return None


class Vfncvt_rtz_x_f_w(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfncvt_rtz_x_f_w', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing float to signed int convert RTZ
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, dsew)
            fval = bits_to_float(vs2_val, dsew)
            ival = int(fval)
            mask = (1 << sew) - 1
            if ival & (1 << (sew - 1)):
                ival = ival - (1 << sew)
            xc.write_vec_element(vd, i, sew, ival & mask)

        return None


class Vfsqrt_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfsqrt_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float square root
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        import math
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            result = float_to_bits(math.sqrt(fval), sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfrsqrt7_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfrsqrt7_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float reciprocal square root estimate
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        import math
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            result = float_to_bits(1.0 / math.sqrt(fval), sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfrec7_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfrec7_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float reciprocal estimate
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            result = float_to_bits(1.0 / fval, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfclass_v(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfclass_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float classify
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        import math
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            if math.isinf(fval) and fval > 0:
                result = 1 << 0
            elif math.isinf(fval) and fval < 0:
                result = 1 << 1
            elif math.isnan(fval):
                result = 1 << 9
            elif fval == 0.0 and math.copysign(1.0, fval) < 0:
                result = 1 << 3
            elif fval == 0.0:
                result = 1 << 4
            else:
                result = 0
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmfeq_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmfeq_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mask set if equal VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            bit_val = 1 if f1 == f2 else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmfle_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmfle_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mask set if less than or equal VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            bit_val = 1 if f1 <= f2 else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmflt_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmflt_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mask set if less than VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            bit_val = 1 if f1 < f2 else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmfne_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmfne_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mask set if not equal VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            bit_val = 1 if f1 != f2 else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vfdiv_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfdiv_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float div VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            result = float_to_bits(f1 / f2, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfmul_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmul_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mul VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            result = float_to_bits(f1 * f2, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfmadd_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmadd_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mul-add VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs3_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            f3 = bits_to_float(vs2_val, sew)
            result = float_to_bits(f1 * f2 + f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfnmadd_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfnmadd_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float neg mul-add VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs3_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            f3 = bits_to_float(vs2_val, sew)
            result = float_to_bits(-(f1 * f2) - f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfmsub_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmsub_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mul-sub VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs3_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            f3 = bits_to_float(vs2_val, sew)
            result = float_to_bits(f1 * f2 - f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfnmsub_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfnmsub_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float neg mul-sub VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs3_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            f3 = bits_to_float(vs2_val, sew)
            result = float_to_bits(-(f1 * f2) + f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfmacc_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmacc_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mul-acc VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs1_val, sew)
            f2 = bits_to_float(vs2_val, sew)
            f3 = bits_to_float(vs3_val, sew)
            result = float_to_bits(f1 * f2 + f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfnmacc_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfnmacc_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float neg mul-acc VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs1_val, sew)
            f2 = bits_to_float(vs2_val, sew)
            f3 = bits_to_float(vs3_val, sew)
            result = float_to_bits(-(f1 * f2) - f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfmsac_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmsac_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mul-acc sub VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs1_val, sew)
            f2 = bits_to_float(vs2_val, sew)
            f3 = bits_to_float(vs3_val, sew)
            result = float_to_bits(f1 * f2 - f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfnmsac_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfnmsac_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float neg mul-acc sub VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs1_val, sew)
            f2 = bits_to_float(vs2_val, sew)
            f3 = bits_to_float(vs3_val, sew)
            result = float_to_bits(-(f1 * f2) + f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfwredusum_vs(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwredusum_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening reduction unordered sum
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        result = bits_to_float(xc.read_vec_element(vs1, 0, dsew), dsew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            result = result + fval
        xc.write_vec_element(vd, 0, dsew, float_to_bits(result, dsew))

        return None


class Vfwredosum_vs(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwredosum_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening reduction ordered sum
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        result = bits_to_float(xc.read_vec_element(vs1, 0, dsew), dsew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            fval = bits_to_float(vs2_val, sew)
            result = result + fval
        xc.write_vec_element(vd, 0, dsew, float_to_bits(result, dsew))

        return None


class Vfwadd_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwadd_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening add VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            result = float_to_bits(f1 + f2, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwsub_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwsub_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening sub VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            result = float_to_bits(f1 - f2, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwadd_wv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwadd_wv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening add WV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, dsew)
            f1 = bits_to_float(vs2_val, dsew)
            f2 = bits_to_float(vs1_val, sew)
            result = float_to_bits(f1 + f2, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwsub_wv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwsub_wv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening sub WV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, dsew)
            f1 = bits_to_float(vs2_val, dsew)
            f2 = bits_to_float(vs1_val, sew)
            result = float_to_bits(f1 - f2, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwmul_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwmul_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening mul VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f2 = bits_to_float(vs1_val, sew)
            result = float_to_bits(f1 * f2, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwmacc_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwmacc_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening mul-acc VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vd_val = xc.read_vec_element(vd, i, dsew)
            f1 = bits_to_float(vs1_val, sew)
            f2 = bits_to_float(vs2_val, sew)
            fd = bits_to_float(vd_val, dsew)
            result = float_to_bits((f1 * f2) + fd, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwnmacc_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwnmacc_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening neg mul-acc VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vd_val = xc.read_vec_element(vd, i, dsew)
            f1 = bits_to_float(vs1_val, sew)
            f2 = bits_to_float(vs2_val, sew)
            fd = bits_to_float(vd_val, dsew)
            result = float_to_bits((-f1 * f2) - fd, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwmsac_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwmsac_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening mul-sub VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vd_val = xc.read_vec_element(vd, i, dsew)
            f1 = bits_to_float(vs1_val, sew)
            f2 = bits_to_float(vs2_val, sew)
            fd = bits_to_float(vd_val, dsew)
            result = float_to_bits((f1 * f2) - fd, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwnmsac_vv(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwnmsac_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening neg mul-sub VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vd_val = xc.read_vec_element(vd, i, dsew)
            f1 = bits_to_float(vs1_val, sew)
            f2 = bits_to_float(vs2_val, sew)
            fd = bits_to_float(vd_val, dsew)
            result = float_to_bits((-f1 * f2) + fd, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vredsum_vs(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vredsum_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector reduction sum
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        result = xc.read_vec_element(vs1, 0, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (result + vs2_val) & mask
        xc.write_vec_element(vd, 0, sew, result)

        return None


class Vredand_vs(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vredand_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector reduction AND
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        result = xc.read_vec_element(vs1, 0, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = result & vs2_val
        xc.write_vec_element(vd, 0, sew, result)

        return None


class Vredor_vs(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vredor_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector reduction OR
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        result = xc.read_vec_element(vs1, 0, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = result | vs2_val
        xc.write_vec_element(vd, 0, sew, result)

        return None


class Vredxor_vs(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vredxor_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector reduction XOR
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        result = xc.read_vec_element(vs1, 0, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = result ^ vs2_val
        xc.write_vec_element(vd, 0, sew, result)

        return None


class Vredminu_vs(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vredminu_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector reduction unsigned min
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        result = xc.read_vec_element(vs1, 0, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs2_val < result:
                result = vs2_val
        xc.write_vec_element(vd, 0, sew, result)

        return None


class Vredmin_vs(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vredmin_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector reduction signed min
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        sign_bit = 1 << (sew - 1)
        vs1_val = xc.read_vec_element(vs1, 0, sew)
        result_s = vs1_val - (2 * sign_bit if vs1_val & sign_bit else 0)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            if vs2_s < result_s:
                result_s = vs2_s
        xc.write_vec_element(vd, 0, sew, result_s & ((1 << sew) - 1))

        return None


class Vredmaxu_vs(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vredmaxu_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector reduction unsigned max
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        result = xc.read_vec_element(vs1, 0, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs2_val > result:
                result = vs2_val
        xc.write_vec_element(vd, 0, sew, result)

        return None


class Vredmax_vs(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vredmax_vs', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector reduction signed max
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        sign_bit = 1 << (sew - 1)
        vs1_val = xc.read_vec_element(vs1, 0, sew)
        result_s = vs1_val - (2 * sign_bit if vs1_val & sign_bit else 0)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            if vs2_s > result_s:
                result_s = vs2_s
        xc.write_vec_element(vd, 0, sew, result_s & ((1 << sew) - 1))

        return None


class Vaaddu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vaaddu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector averaging add unsigned VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val + vs1_val) >> 1
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vaadd_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vaadd_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector averaging add signed VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs1_s = vs1_val - (2 * sign_bit if vs1_val & sign_bit else 0)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = (vs2_s + vs1_s) >> 1
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vasubu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vasubu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector averaging subtract unsigned VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val - vs1_val) >> 1
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vasub_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vasub_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector averaging subtract signed VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs1_s = vs1_val - (2 * sign_bit if vs1_val & sign_bit else 0)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = (vs2_s - vs1_s) >> 1
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vclmul_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vclmul_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector carry-less multiply VV (simplified)
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            src1 = xc.read_vec_element(vs1, i, sew)
            src2 = xc.read_vec_element(vs2, i, sew)
            result = 0
            for j in range(sew):
                if (src2 >> j) & 1:
                    result ^= src1 << j
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vclmulh_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vclmulh_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector carry-less multiply high VV (simplified)
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            src1 = xc.read_vec_element(vs1, i, sew)
            src2 = xc.read_vec_element(vs2, i, sew)
            result = 0
            for j in range(1, sew):
                if (src2 >> j) & 1:
                    result ^= src1 >> (sew - j)
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vmv_x_s(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmv_x_s', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector move to scalar
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        val = xc.read_vec_element(vs2, 0, sew)
        xc.set_int_reg(vd, val)

        return None


class Vcpop_m(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vcpop_m', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask population count
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vm = VM(self.machInst)
        popcount = 0
        for i in range(vl):
            vs2_bit = xc.read_vec_element(vs2, i, 1)
            if vm:
                popcount += vs2_bit
            else:
                v0_bit = xc.read_vec_element(0, i, 1)
                popcount += (vs2_bit & v0_bit)
        xc.set_int_reg(vd, popcount)

        return None


class Vfirst_m(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfirst_m', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask find first set
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vm = VM(self.machInst)
        pos = -1
        for i in range(vl):
            if vm == 0:
                v0_bit = xc.read_vec_element(0, i, 1)
                if v0_bit == 0:
                    continue
            vs2_bit = xc.read_vec_element(vs2, i, 1)
            if vs2_bit:
                pos = i
                break
        xc.set_int_reg(vd, pos)

        return None


class Vzext_vf8(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vzext_vf8', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector zero extend VF8 (1/8 width -> full width)
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        src_sew = sew // 8
        src_mask = (1 << src_sew) - 1
        for i in range(vl):
            val = xc.read_vec_element(vs2, i, src_sew) & src_mask
            xc.write_vec_element(vd, i, sew, val)

        return None


class Vsext_vf8(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsext_vf8', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector sign extend VF8 (1/8 width -> full width)
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        src_sew = sew // 8
        src_mask = (1 << src_sew) - 1
        sign_bit = 1 << (src_sew - 1)
        for i in range(vl):
            val = xc.read_vec_element(vs2, i, src_sew) & src_mask
            if val & sign_bit:
                val = val - (1 << src_sew)
            xc.write_vec_element(vd, i, sew, val)

        return None


class Vzext_vf4(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vzext_vf4', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector zero extend VF4 (1/4 width -> full width)
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        src_sew = sew // 4
        src_mask = (1 << src_sew) - 1
        for i in range(vl):
            val = xc.read_vec_element(vs2, i, src_sew) & src_mask
            xc.write_vec_element(vd, i, sew, val)

        return None


class Vsext_vf4(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsext_vf4', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector sign extend VF4 (1/4 width -> full width)
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        src_sew = sew // 4
        src_mask = (1 << src_sew) - 1
        sign_bit = 1 << (src_sew - 1)
        for i in range(vl):
            val = xc.read_vec_element(vs2, i, src_sew) & src_mask
            if val & sign_bit:
                val = val - (1 << src_sew)
            xc.write_vec_element(vd, i, sew, val)

        return None


class Vzext_vf2(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vzext_vf2', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector zero extend VF2 (1/2 width -> full width)
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        src_sew = sew // 2
        src_mask = (1 << src_sew) - 1
        for i in range(vl):
            val = xc.read_vec_element(vs2, i, src_sew) & src_mask
            xc.write_vec_element(vd, i, sew, val)

        return None


class Vsext_vf2(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsext_vf2', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector sign extend VF2 (1/2 width -> full width)
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        src_sew = sew // 2
        src_mask = (1 << src_sew) - 1
        sign_bit = 1 << (src_sew - 1)
        for i in range(vl):
            val = xc.read_vec_element(vs2, i, src_sew) & src_mask
            if val & sign_bit:
                val = val - (1 << src_sew)
            xc.write_vec_element(vd, i, sew, val)

        return None


class Vmsbf_m(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsbf_m', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set before first
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vm = VM(self.machInst)
        has_one = False
        for i in range(vl):
            vs2_bit = xc.read_vec_element(vs2, i, 1)
            if vm or xc.read_vec_element(0, i, 1):
                res = 0
                if not has_one and not vs2_bit:
                    res = 1
                elif not has_one and vs2_bit:
                    has_one = True
                xc.write_vec_element(vd, i, 1, res)

        return None


class Vmsof_m(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsof_m', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set only first
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vm = VM(self.machInst)
        has_one = False
        for i in range(vl):
            vs2_bit = xc.read_vec_element(vs2, i, 1)
            if vm or xc.read_vec_element(0, i, 1):
                res = 0
                if not has_one and vs2_bit:
                    has_one = True
                    res = 1
                xc.write_vec_element(vd, i, 1, res)

        return None


class Vmsif_m(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsif_m', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set including first
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vm = VM(self.machInst)
        has_one = False
        for i in range(vl):
            vs2_bit = xc.read_vec_element(vs2, i, 1)
            if vm or xc.read_vec_element(0, i, 1):
                res = 0
                if not has_one and not vs2_bit:
                    res = 1
                elif not has_one and vs2_bit:
                    has_one = True
                    res = 1
                xc.write_vec_element(vd, i, 1, res)

        return None


class Viota_m(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('viota_m', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector iota
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        vm = VM(self.machInst)
        cnt = 0
        for i in range(vl):
            if vm or xc.read_vec_element(0, i, 1):
                xc.write_vec_element(vd, i, sew, cnt)
                vs2_bit = xc.read_vec_element(vs2, i, 1)
                if vs2_bit:
                    cnt = cnt + 1

        return None


class Vid_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vid_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector index
        vd = VD(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            xc.write_vec_element(vd, i, sew, i)

        return None


class Vcompress_vm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vcompress_vm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector compress
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        buf = []
        for i in range(vl):
            mask_bit = xc.read_vec_element(vs1, i, 1)
            if mask_bit:
                val = xc.read_vec_element(vs2, i, sew)
                buf.append(val)
        for i in range(len(buf)):
            xc.write_vec_element(vd, i, sew, buf[i])
        for i in range(len(buf), vl):
            xc.write_vec_element(vd, i, sew, 0)

        return None


class Vmandn_mm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmandn_mm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask AND-NOT
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        for i in range(vl):
            vs2_bit = xc.read_vec_element(vs2, i, 1)
            vs1_bit = xc.read_vec_element(vs1, i, 1)
            result = vs2_bit & (1 - vs1_bit)
            xc.write_vec_element(vd, i, 1, result)

        return None


class Vmand_mm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmand_mm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask AND
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        for i in range(vl):
            vs2_bit = xc.read_vec_element(vs2, i, 1)
            vs1_bit = xc.read_vec_element(vs1, i, 1)
            result = vs2_bit & vs1_bit
            xc.write_vec_element(vd, i, 1, result)

        return None


class Vmor_mm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmor_mm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask OR
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        for i in range(vl):
            vs2_bit = xc.read_vec_element(vs2, i, 1)
            vs1_bit = xc.read_vec_element(vs1, i, 1)
            result = vs2_bit | vs1_bit
            xc.write_vec_element(vd, i, 1, result)

        return None


class Vmxor_mm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmxor_mm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask XOR
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        for i in range(vl):
            vs2_bit = xc.read_vec_element(vs2, i, 1)
            vs1_bit = xc.read_vec_element(vs1, i, 1)
            result = vs2_bit ^ vs1_bit
            xc.write_vec_element(vd, i, 1, result)

        return None


class Vmorn_mm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmorn_mm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask OR-NOT
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        for i in range(vl):
            vs2_bit = xc.read_vec_element(vs2, i, 1)
            vs1_bit = xc.read_vec_element(vs1, i, 1)
            result = vs2_bit | (1 - vs1_bit)
            xc.write_vec_element(vd, i, 1, result)

        return None


class Vmnand_mm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmnand_mm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask NAND
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        for i in range(vl):
            vs2_bit = xc.read_vec_element(vs2, i, 1)
            vs1_bit = xc.read_vec_element(vs1, i, 1)
            result = 1 - (vs2_bit & vs1_bit)
            xc.write_vec_element(vd, i, 1, result)

        return None


class Vmnor_mm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmnor_mm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask NOR
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        for i in range(vl):
            vs2_bit = xc.read_vec_element(vs2, i, 1)
            vs1_bit = xc.read_vec_element(vs1, i, 1)
            result = 1 - (vs2_bit | vs1_bit)
            xc.write_vec_element(vd, i, 1, result)

        return None


class Vmxnor_mm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmxnor_mm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask XNOR
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        for i in range(vl):
            vs2_bit = xc.read_vec_element(vs2, i, 1)
            vs1_bit = xc.read_vec_element(vs1, i, 1)
            result = 1 - (vs2_bit ^ vs1_bit)
            xc.write_vec_element(vd, i, 1, result)

        return None


class Vdivu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vdivu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unsigned divide VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs1_val == 0:
                result = mask  # Division by zero: all ones
            else:
                result = vs2_val // vs1_val
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vdiv_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vdiv_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector signed divide VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs1_s = vs1_val - (2 * sign_bit if vs1_val & sign_bit else 0)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            if vs1_s == 0:
                result = -1  # Division by zero: -1
            elif vs1_s == -1 and vs2_s == -sign_bit:
                result = -sign_bit  # Overflow
            else:
                result = vs2_s // vs1_s
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vremu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vremu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unsigned remainder VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs1_val == 0:
                result = vs2_val  # Remainder by zero: vs2
            else:
                result = vs2_val % vs1_val
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vrem_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vrem_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector signed remainder VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs1_s = vs1_val - (2 * sign_bit if vs1_val & sign_bit else 0)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            if vs1_s == 0:
                result = vs2_s  # Remainder by zero: vs2
            elif vs1_s == -1 and vs2_s == -sign_bit:
                result = 0  # Overflow
            else:
                result = vs2_s % vs1_s
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vmulhu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmulhu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector multiply high unsigned VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = ((vs2_val * vs1_val) >> sew) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmul_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmul_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector multiply VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val * vs1_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmulhsu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmulhsu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector multiply high signed-unsigned VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)  # unsigned
            vs2_val = xc.read_vec_element(vs2, i, sew)  # signed
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = ((vs2_s * vs1_val) >> sew) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmulh_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmulh_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector multiply high signed VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs1_s = vs1_val - (2 * sign_bit if vs1_val & sign_bit else 0)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = ((vs2_s * vs1_s) >> sew) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmadd_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmadd_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector multiply-add VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            result = (vs3_val * vs1_val + vs2_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vnmsub_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnmsub_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector negative multiply-subtract VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            result = (-(vs3_val * vs1_val) + vs2_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmacc_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmacc_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector multiply-accumulate VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            result = (vs2_val * vs1_val + vs3_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vnmsac_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnmsac_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector negative multiply-accumulate VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            result = (-(vs2_val * vs1_val) + vs3_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vwaddu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwaddu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening unsigned add VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val + vs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwadd_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwadd_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed add VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs1_val & sign_bit:
                vs1_val = vs1_val - (1 << sew)
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << sew)
            result = (vs2_val + vs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwsubu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwsubu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening unsigned sub VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val - vs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwsub_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwsub_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed sub VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs1_val & sign_bit:
                vs1_val = vs1_val - (1 << sew)
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << sew)
            result = (vs2_val - vs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwaddu_wv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwaddu_wv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening unsigned add WV (widened dest)
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            result = (vs2_val + vs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwadd_wv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwadd_wv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed add WV (widened dest)
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            if vs1_val & sign_bit:
                vs1_val = vs1_val - (1 << sew)
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            sign_bit2 = 1 << (sew * 2 - 1)
            if vs2_val & sign_bit2:
                vs2_val = vs2_val - (1 << (sew * 2))
            result = (vs2_val + vs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwsubu_wv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwsubu_wv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening unsigned sub WV (widened dest)
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            result = (vs2_val - vs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwsub_wv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwsub_wv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed sub WV (widened dest)
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            if vs1_val & sign_bit:
                vs1_val = vs1_val - (1 << sew)
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            sign_bit2 = 1 << (sew * 2 - 1)
            if vs2_val & sign_bit2:
                vs2_val = vs2_val - (1 << (sew * 2))
            result = (vs2_val - vs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwmulu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwmulu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening unsigned multiply VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val * vs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwmulsu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwmulsu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed-unsigned multiply VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            if vs1_val & sign_bit:
                vs1_val = vs1_val - (1 << sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val * vs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwmul_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwmul_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed multiply VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            if vs1_val & sign_bit:
                vs1_val = vs1_val - (1 << sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << sew)
            result = (vs2_val * vs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwmaccu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwmaccu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening unsigned multiply-accumulate VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew * 2)
            result = (vs1_val * vs2_val + vs3_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwmacc_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwmacc_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed multiply-accumulate VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            if vs1_val & sign_bit:
                vs1_val = vs1_val - (1 << sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << sew)
            vs3_val = xc.read_vec_element(vs3, i, sew * 2)
            sign_bit2 = 1 << (sew * 2 - 1)
            if vs3_val & sign_bit2:
                vs3_val = vs3_val - (1 << (sew * 2))
            result = (vs1_val * vs2_val + vs3_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwmaccsu_vv(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwmaccsu_vv', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed-unsigned multiply-accumulate VV
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            if vs1_val & sign_bit:
                vs1_val = vs1_val - (1 << sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew * 2)
            sign_bit2 = 1 << (sew * 2 - 1)
            if vs3_val & sign_bit2:
                vs3_val = vs3_val - (1 << (sew * 2))
            result = (vs1_val * vs2_val + vs3_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vadd_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vadd_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector add VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        imm = SIMM5(self.machInst)
        # Sign extend 5-bit immediate
        if imm & 0x10:
            imm = imm - 0x20
        imm = imm & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val + imm) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vrsub_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vrsub_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector reverse subtract VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        imm = imm & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (imm - vs2_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vand_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vand_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector AND VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        imm = imm & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val & imm
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vor_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vor_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector OR VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        imm = imm & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val | imm
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vxor_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vxor_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector XOR VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        imm = imm & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val ^ imm
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vslideup_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vslideup_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector slide up VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        offset = SIMM5(self.machInst)
        for i in range(vl):
            if i < offset:
                pass  # Keep old value (vd[i] unchanged)
            else:
                src_idx = i - offset
                val = xc.read_vec_element(vs2, src_idx, sew)
                xc.write_vec_element(vd, i, sew, val)

        return None


class Vslidedown_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vslidedown_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector slide down VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        offset = SIMM5(self.machInst)
        for i in range(vl):
            src_idx = i + offset
            if src_idx < vl:
                val = xc.read_vec_element(vs2, src_idx, sew)
                xc.write_vec_element(vd, i, sew, val)
            else:
                xc.write_vec_element(vd, i, sew, 0)

        return None


class Vrgather_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vrgather_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector gather VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        vlmax = get_vlmax(vtype, 128)
        idx = SIMM5(self.machInst)
        if idx >= vlmax:
            for i in range(vl):
                xc.write_vec_element(vd, i, sew, 0)
        else:
            for i in range(vl):
                val = xc.read_vec_element(vs2, idx, sew)
                xc.write_vec_element(vd, i, sew, val)

        return None


class Vadc_vim(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vadc_vim', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector add with carry VIM
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        imm = sext(IMM5(self.machInst), 5)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            # Get mask bit from v0
            v0_val = xc.read_vec_element(0, i, 1)
            result = (vs2_val + imm + v0_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vror_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vror_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector rotate right VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        shamt = imm & (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = ((vs2_val >> shamt) | (vs2_val << (sew - shamt))) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmerge_vim(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmerge_vim', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector merge VIM
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        imm = imm & mask
        for i in range(vl):
            v0_mask = xc.read_vec_element(0, i, 1)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = imm if v0_mask else vs2_val
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmv_v_i(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmv_v_i', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector move immediate
        vd = VD(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        imm = imm & mask
        for i in range(vl):
            xc.write_vec_element(vd, i, sew, imm)

        return None


class Vsaddu_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsaddu_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating add unsigned VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        imm = imm & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val + imm
            if result > mask:
                result = mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vsadd_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsadd_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating add signed VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        max_val = sign_bit - 1
        min_val = -sign_bit
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = vs2_s + imm
            if result > max_val:
                result = max_val
            elif result < min_val:
                result = min_val
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vsll_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsll_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector shift left logical VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        shamt = imm & (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val << shamt) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vsrl_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsrl_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector shift right logical VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        shamt = imm & (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val >> shamt
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vssrl_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssrl_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating shift right logical VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        shamt = imm & (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val >> shamt) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vsra_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsra_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector shift right arithmetic VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        shamt = imm & (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_signed = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = vs2_signed >> shamt
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vssra_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssra_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating shift right arithmetic VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        shamt = imm & (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_signed = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = vs2_signed >> shamt
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vmv1r_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmv1r_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector move 1 register
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vlen = 128
        elems = vlen // 8
        for i in range(elems):
            val = xc.read_vec_element(vs2, i, 8)
            xc.write_vec_element(vd, i, 8, val)

        return None


class Vmv2r_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmv2r_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector move 2 registers
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vlen = 128
        elems = (vlen * 2) // 8
        for i in range(elems):
            val = xc.read_vec_element(vs2, i, 8)
            xc.write_vec_element(vd, i, 8, val)

        return None


class Vmv4r_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmv4r_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector move 4 registers
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vlen = 128
        elems = (vlen * 4) // 8
        for i in range(elems):
            val = xc.read_vec_element(vs2, i, 8)
            xc.write_vec_element(vd, i, 8, val)

        return None


class Vmv8r_v(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmv8r_v', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector move 8 registers
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vlen = 128
        elems = (vlen * 8) // 8
        for i in range(elems):
            val = xc.read_vec_element(vs2, i, 8)
            xc.write_vec_element(vd, i, 8, val)

        return None


class Vmadc_vim(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmadc_vim', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask add with carry VIM
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        imm = sext(IMM5(self.machInst), 5)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            v0_bit = xc.read_vec_element(0, i, 1)
            carry = 1 if (vs2_val + imm + v0_bit) > mask else 0
            xc.write_vec_element(vd, i, 1, carry)

        return None


class Vmadc_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmadc_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask add with carry VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        imm = sext(IMM5(self.machInst), 5)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            carry = 1 if (vs2_val + imm) > mask else 0
            xc.write_vec_element(vd, i, 1, carry)

        return None


class Vmseq_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmseq_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if equal VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            bit_val = 1 if vs2_val == imm else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsne_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsne_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if not equal VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            bit_val = 1 if vs2_val != imm else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsleu_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsleu_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if less than or equal unsigned VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        imm = imm & ((1 << sew) - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            bit_val = 1 if vs2_val <= imm else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsle_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsle_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if less than or equal signed VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        sign_bit = 1 << (sew - 1)
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            bit_val = 1 if vs2_s <= imm else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsgtu_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsgtu_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if greater than unsigned VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        imm = imm & ((1 << sew) - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            bit_val = 1 if vs2_val > imm else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsgt_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsgt_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if greater than signed VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        sign_bit = 1 << (sew - 1)
        imm = SIMM5(self.machInst)
        if imm & 0x10:
            imm = imm - 0x20
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            bit_val = 1 if vs2_s > imm else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vnsrl_wi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnsrl_wi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing shift right logical WI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        imm = IMM5(self.machInst) & ((sew * 2) - 1)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            result = (vs2_val >> imm) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vnsra_wi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnsra_wi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing shift right arithmetic WI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        imm = IMM5(self.machInst) & ((sew * 2) - 1)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew * 2 - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << (sew * 2))
            result = (vs2_val >> imm) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vnclipu_wi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnclipu_wi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing unsigned clip WI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        imm = IMM5(self.machInst) & ((sew * 2) - 1)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            round_add = 1 << (imm - 1) if imm > 0 else 0
            res = (vs2_val + round_add) >> imm
            if res > mask:
                res = mask
            xc.write_vec_element(vd, i, sew, res)

        return None


class Vnclip_wi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnclip_wi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing signed clip WI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        imm = IMM5(self.machInst) & ((sew * 2) - 1)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew * 2 - 1)
        max_val = mask >> 1
        min_val = -(max_val + 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << (sew * 2))
            round_add = 1 << (imm - 1) if imm > 0 else 0
            res = (vs2_val + round_add) >> imm
            if res > max_val:
                res = max_val
            elif res < min_val:
                res = min_val
            xc.write_vec_element(vd, i, sew, res & mask)

        return None


class Vwsll_vi(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwsll_vi', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening shift left logical VI
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        imm = IMM5(self.machInst) & ((sew * 2) - 1)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val << imm) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vadd_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vadd_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector add VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val + rs1_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vandn_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vandn_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector AND-NOT VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val & (~rs1_val & mask)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vsub_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsub_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector subtract VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val - rs1_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vrsub_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vrsub_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector reverse subtract VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (rs1_val - vs2_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vminu_vx(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'VS2']
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vminu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[i] = min(Vs2[i], Rs1)

        return None


class Vmin_vx(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'VS2']
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vmin_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[i] = min(Vs2[i], Rs1)

        return None


class Vmaxu_vx(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'VS2']
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vmaxu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[i] = max(Vs2[i], Rs1)

        return None


class Vmax_vx(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'VS2']
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vmax_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[i] = max(Vs2[i], Rs1)

        return None


class Vand_vx(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'VS2']
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vand_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[i] = Vs2[i] & Rs1

        return None


class Vor_vx(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'VS2']
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vor_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[i] = Vs2[i] | Rs1

        return None


class Vxor_vx(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'VS2']
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vxor_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[i] = Vs2[i] ^ Rs1

        return None


class Vslideup_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vslideup_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector slide up VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        offset = xc.get_int_reg(rs1)
        for i in range(vl):
            if i < offset:
                pass  # Keep old value (vd[i] unchanged)
            else:
                src_idx = i - offset
                val = xc.read_vec_element(vs2, src_idx, sew)
                xc.write_vec_element(vd, i, sew, val)

        return None


class Vslidedown_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vslidedown_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector slide down VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        offset = xc.get_int_reg(rs1)
        for i in range(vl):
            src_idx = i + offset
            if src_idx < vl:
                val = xc.read_vec_element(vs2, src_idx, sew)
                xc.write_vec_element(vd, i, sew, val)
            else:
                xc.write_vec_element(vd, i, sew, 0)

        return None


class Vrgather_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vrgather_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector gather VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        vlmax = get_vlmax(vtype, 128)
        idx = xc.get_int_reg(rs1)
        if idx >= vlmax:
            for i in range(vl):
                xc.write_vec_element(vd, i, sew, 0)
        else:
            for i in range(vl):
                val = xc.read_vec_element(vs2, idx, sew)
                xc.write_vec_element(vd, i, sew, val)

        return None


class Vadc_vxm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vadc_vxm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector add with carry VXM
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            v0_val = xc.read_vec_element(0, i, 1)
            result = (vs2_val + rs1_val + v0_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vsbc_vxm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsbc_vxm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector subtract with borrow VXM
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            v0_val = xc.read_vec_element(0, i, 1)
            result = (vs2_val - rs1_val - v0_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vror_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vror_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector rotate right VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        shamt = rs1_val & (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = ((vs2_val >> shamt) | (vs2_val << (sew - shamt))) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vrol_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vrol_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector rotate left VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        shamt = rs1_val & (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = ((vs2_val << shamt) | (vs2_val >> (sew - shamt))) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmerge_vxm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmerge_vxm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector merge VXM
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            v0_mask = xc.read_vec_element(0, i, 1)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = rs1_val if v0_mask else vs2_val
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmv_v_x(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmv_v_x', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector move from scalar
        vd = VD(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            xc.write_vec_element(vd, i, sew, rs1_val)

        return None


class Vsaddu_vx(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'VS2']
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vsaddu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[i] = sat_addu<vu>(Vs2[i], Rs1,
            vxsatptr)

        return None


class Vsadd_vx(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'VS2']
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vsadd_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[i] = sat_add<vi>(Vs2[i], Rs1,
            vxsatptr)

        return None


class Vssubu_vx(Instruction):
    # Instruction flags
    IsInteger = True
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1', 'VS2']
    destRegSpecs = ['VD']

    def __init__(self, machInst):
        super().__init__('vssubu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        Vd[i] = sat_subu<vu>(Vs2[i], Rs1,
            vxsatptr)

        return None


class Vssub_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssub_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating subtract signed VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        max_val = sign_bit - 1
        min_val = -sign_bit
        rs1_val = xc.get_int_reg(rs1) & mask
        rs1_s = rs1_val - (2 * sign_bit if rs1_val & sign_bit else 0)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = vs2_s - rs1_s
            if result > max_val:
                result = max_val
            elif result < min_val:
                result = min_val
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vsmul_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsmul_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating multiply VX (simplified)
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        max_val = sign_bit - 1
        min_val = -sign_bit
        rs1_val = xc.get_int_reg(rs1) & mask
        rs1_s = rs1_val - (2 * sign_bit if rs1_val & sign_bit else 0)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = vs2_s * rs1_s
            # Saturate
            if result > max_val:
                result = max_val
            elif result < min_val:
                result = min_val
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vsll_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsll_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector shift left logical VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        shamt = rs1_val & (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val << shamt) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vsrl_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsrl_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector shift right logical VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        shamt = rs1_val & (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = vs2_val >> shamt
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vsra_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsra_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector shift right arithmetic VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        rs1_val = xc.get_int_reg(rs1)
        shamt = rs1_val & (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_signed = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = vs2_signed >> shamt
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vssrl_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssrl_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating shift right logical VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        shamt = rs1_val & (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val >> shamt) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vssra_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vssra_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector saturating shift right arithmetic VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        rs1_val = xc.get_int_reg(rs1) & mask
        shamt = rs1_val & (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_signed = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = vs2_signed >> shamt
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vnsrl_wx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnsrl_wx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing shift right logical WX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1) & ((sew * 2) - 1)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            result = (vs2_val >> rs1_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vnsra_wx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnsra_wx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing shift right arithmetic WX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1) & ((sew * 2) - 1)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew * 2 - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << (sew * 2))
            result = (vs2_val >> rs1_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vnclipu_wx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnclipu_wx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing unsigned clip WX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1) & ((sew * 2) - 1)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            round_add = 1 << (rs1_val - 1) if rs1_val > 0 else 0
            res = (vs2_val + round_add) >> rs1_val
            if res > mask:
                res = mask
            xc.write_vec_element(vd, i, sew, res)

        return None


class Vnclip_wx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnclip_wx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector narrowing signed clip WX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1) & ((sew * 2) - 1)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew * 2 - 1)
        max_val = mask >> 1
        min_val = -(max_val + 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << (sew * 2))
            round_add = 1 << (rs1_val - 1) if rs1_val > 0 else 0
            res = (vs2_val + round_add) >> rs1_val
            if res > max_val:
                res = max_val
            elif res < min_val:
                res = min_val
            xc.write_vec_element(vd, i, sew, res & mask)

        return None


class Vmadc_vxm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmadc_vxm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask add with carry VXM
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            v0_bit = xc.read_vec_element(0, i, 1)
            carry = 1 if (vs2_val + rs1_val + v0_bit) > mask else 0
            xc.write_vec_element(vd, i, 1, carry)

        return None


class Vmadc_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmadc_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask add with carry VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << sew) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            carry = 1 if (vs2_val + rs1_val) > mask else 0
            xc.write_vec_element(vd, i, 1, carry)

        return None


class Vmsbc_vxm(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsbc_vxm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask subtract with borrow VXM
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            v0_bit = xc.read_vec_element(0, i, 1)
            borrow = 1 if vs2_val < (rs1_val + v0_bit) else 0
            xc.write_vec_element(vd, i, 1, borrow)

        return None


class Vmsbc_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsbc_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask subtract with borrow VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            borrow = 1 if vs2_val < rs1_val else 0
            xc.write_vec_element(vd, i, 1, borrow)

        return None


class Vmseq_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmseq_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if equal VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1) & ((1 << sew) - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            bit_val = 1 if vs2_val == rs1_val else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsne_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsne_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if not equal VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1) & ((1 << sew) - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            bit_val = 1 if vs2_val != rs1_val else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsltu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsltu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if less than unsigned VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1) & ((1 << sew) - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            bit_val = 1 if vs2_val < rs1_val else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmslt_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmslt_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if less than signed VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        sign_bit = 1 << (sew - 1)
        rs1_val = xc.get_int_reg(rs1) & ((1 << sew) - 1)
        rs1_s = rs1_val - (2 * sign_bit if rs1_val & sign_bit else 0)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            bit_val = 1 if vs2_s < rs1_s else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsleu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsleu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if less than or equal unsigned VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1) & ((1 << sew) - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            bit_val = 1 if vs2_val <= rs1_val else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsle_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsle_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if less than or equal signed VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        sign_bit = 1 << (sew - 1)
        rs1_val = xc.get_int_reg(rs1) & ((1 << sew) - 1)
        rs1_s = rs1_val - (2 * sign_bit if rs1_val & sign_bit else 0)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            bit_val = 1 if vs2_s <= rs1_s else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsgtu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsgtu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if greater than unsigned VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1) & ((1 << sew) - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            bit_val = 1 if vs2_val > rs1_val else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmsgt_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmsgt_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector mask set if greater than signed VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        sign_bit = 1 << (sew - 1)
        rs1_val = xc.get_int_reg(rs1) & ((1 << sew) - 1)
        rs1_s = rs1_val - (2 * sign_bit if rs1_val & sign_bit else 0)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            bit_val = 1 if vs2_s > rs1_s else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vwsll_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwsll_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening shift left logical VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1) & ((sew * 2) - 1)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val << rs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vfadd_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfadd_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float add VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            result = float_to_bits(f1 + f2, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfsub_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfsub_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float sub VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            result = float_to_bits(f1 - f2, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfmin_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmin_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float min VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            result = float_to_bits(min(f1, f2), sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfmax_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmax_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float max VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            result = float_to_bits(max(f1, f2), sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfsgnj_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfsgnj_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float sign inject VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            result = float_to_bits(abs(f1) * (1 if f2 >= 0 else -1), sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfsgnjn_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfsgnjn_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float sign inject negate VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            result = float_to_bits(abs(f1) * (-1 if f2 >= 0 else 1), sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfsgnjx_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfsgnjx_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float sign inject xor VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            sign = 1 if (f1 >= 0) == (f2 >= 0) else -1
            result = float_to_bits(abs(f1) * sign, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfslide1up_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfslide1up_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float slide 1 up VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_float_reg(rs1)
        f_scalar = bits_to_float(rs1_val, sew)
        scalar_bits = float_to_bits(f_scalar, sew)
        for i in range(vl):
            if i == 0:
                xc.write_vec_element(vd, i, sew, scalar_bits)
            else:
                val = xc.read_vec_element(vs2, i - 1, sew)
                xc.write_vec_element(vd, i, sew, val)

        return None


class Vfslide1down_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfslide1down_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float slide 1 down VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_float_reg(rs1)
        f_scalar = bits_to_float(rs1_val, sew)
        scalar_bits = float_to_bits(f_scalar, sew)
        for i in range(vl):
            if i == vl - 1:
                xc.write_vec_element(vd, i, sew, scalar_bits)
            else:
                val = xc.read_vec_element(vs2, i + 1, sew)
                xc.write_vec_element(vd, i, sew, val)

        return None


class Vfmv_s_f(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmv_s_f', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float move to scalar
        vd = VD(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f_scalar = bits_to_float(rs1_val, sew)
        scalar_bits = float_to_bits(f_scalar, sew)
        if vl > 0:
            xc.write_vec_element(vd, 0, sew, scalar_bits)

        return None


class Vfmerge_vfm(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmerge_vfm', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float merge VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f_scalar = bits_to_float(rs1_val, sew)
        scalar_bits = float_to_bits(f_scalar, sew)
        for i in range(vl):
            mask_bit = xc.read_vec_element(0, i, 1)
            if mask_bit:
                xc.write_vec_element(vd, i, sew, scalar_bits)
            else:
                vs2_val = xc.read_vec_element(vs2, i, sew)
                xc.write_vec_element(vd, i, sew, vs2_val)

        return None


class Vfmv_v_f(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmv_v_f', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float move VF
        vd = VD(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f_scalar = bits_to_float(rs1_val, sew)
        scalar_bits = float_to_bits(f_scalar, sew)
        for i in range(vl):
            xc.write_vec_element(vd, i, sew, scalar_bits)

        return None


class Vmfeq_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmfeq_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mask set if equal VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_float_reg(rs1)
        f1 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f2 = bits_to_float(vs2_val, sew)
            bit_val = 1 if f2 == f1 else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmfle_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmfle_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mask set if less than or equal VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_float_reg(rs1)
        f1 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f2 = bits_to_float(vs2_val, sew)
            bit_val = 1 if f2 <= f1 else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmflt_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmflt_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mask set if less than VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_float_reg(rs1)
        f1 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f2 = bits_to_float(vs2_val, sew)
            bit_val = 1 if f2 < f1 else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmfne_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmfne_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mask set if not equal VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_float_reg(rs1)
        f1 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f2 = bits_to_float(vs2_val, sew)
            bit_val = 1 if f2 != f1 else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmfgt_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmfgt_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mask set if greater than VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_float_reg(rs1)
        f1 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f2 = bits_to_float(vs2_val, sew)
            bit_val = 1 if f2 > f1 else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vmfge_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmfge_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mask set if greater than or equal VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_float_reg(rs1)
        f1 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f2 = bits_to_float(vs2_val, sew)
            bit_val = 1 if f2 >= f1 else 0
            xc.write_vec_element(vd, i, 1, bit_val)

        return None


class Vfdiv_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfdiv_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float div VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            result = float_to_bits(f1 / f2, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfrdiv_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfrdiv_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float reverse div VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            result = float_to_bits(f2 / f1, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfmul_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmul_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mul VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            result = float_to_bits(f1 * f2, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfrsub_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfrsub_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float reverse sub VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            result = float_to_bits(f2 - f1, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfmadd_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmadd_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mul-add VF
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs3_val, sew)
            f3 = bits_to_float(vs2_val, sew)
            result = float_to_bits(f1 * f2 + f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfnmadd_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfnmadd_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float neg mul-add VF
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs3_val, sew)
            f3 = bits_to_float(vs2_val, sew)
            result = float_to_bits(-(f1 * f2) - f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfmsub_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmsub_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mul-sub VF
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs3_val, sew)
            f3 = bits_to_float(vs2_val, sew)
            result = float_to_bits(f1 * f2 - f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfnmsub_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfnmsub_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float neg mul-sub VF
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs3_val, sew)
            f3 = bits_to_float(vs2_val, sew)
            result = float_to_bits(-(f1 * f2) + f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfmacc_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmacc_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mul-acc VF
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f3 = bits_to_float(vs3_val, sew)
            result = float_to_bits(f1 * f2 + f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfnmacc_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfnmacc_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float neg mul-acc VF
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f3 = bits_to_float(vs3_val, sew)
            result = float_to_bits(-(f1 * f2) - f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfmsac_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfmsac_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float mul-acc sub VF
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f3 = bits_to_float(vs3_val, sew)
            result = float_to_bits(f1 * f2 - f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfnmsac_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfnmsac_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float neg mul-acc sub VF
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs1_val = xc.read_vec_element(vs1, i, sew)
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            f3 = bits_to_float(vs3_val, sew)
            result = float_to_bits(-(f1 * f2) + f3, sew)
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vfwadd_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwadd_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening add VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        rs1_val = xc.get_float_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            result = float_to_bits(f1 + f2, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwsub_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwsub_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening sub VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        rs1_val = xc.get_float_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            result = float_to_bits(f1 - f2, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwadd_wf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwadd_wf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening add WF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        rs1_val = xc.get_float_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, dsew)
            f1 = bits_to_float(vs2_val, dsew)
            result = float_to_bits(f1 + f2, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwsub_wf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwsub_wf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening sub WF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        rs1_val = xc.get_float_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, dsew)
            f1 = bits_to_float(vs2_val, dsew)
            result = float_to_bits(f1 - f2, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwmul_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwmul_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening mul VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        rs1_val = xc.get_float_reg(rs1)
        f2 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            f1 = bits_to_float(vs2_val, sew)
            result = float_to_bits(f1 * f2, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwmacc_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwmacc_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening mul-acc VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        rs1_val = xc.get_float_reg(rs1)
        f1 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vd_val = xc.read_vec_element(vd, i, dsew)
            f2 = bits_to_float(vs2_val, sew)
            fd = bits_to_float(vd_val, dsew)
            result = float_to_bits((f1 * f2) + fd, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwnmacc_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwnmacc_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening neg mul-acc VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        rs1_val = xc.get_float_reg(rs1)
        f1 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vd_val = xc.read_vec_element(vd, i, dsew)
            f2 = bits_to_float(vs2_val, sew)
            fd = bits_to_float(vd_val, dsew)
            result = float_to_bits((-f1 * f2) - fd, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwmsac_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwmsac_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening mul-sub VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        rs1_val = xc.get_float_reg(rs1)
        f1 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vd_val = xc.read_vec_element(vd, i, dsew)
            f2 = bits_to_float(vs2_val, sew)
            fd = bits_to_float(vd_val, dsew)
            result = float_to_bits((f1 * f2) - fd, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vfwnmsac_vf(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vfwnmsac_vf', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector float widening neg mul-sub VF
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        dsew = sew * 2
        rs1_val = xc.get_float_reg(rs1)
        f1 = bits_to_float(rs1_val, sew)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vd_val = xc.read_vec_element(vd, i, dsew)
            f2 = bits_to_float(vs2_val, sew)
            fd = bits_to_float(vd_val, dsew)
            result = float_to_bits((-f1 * f2) + fd, dsew)
            xc.write_vec_element(vd, i, dsew, result)

        return None


class Vaaddu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vaaddu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector averaging add unsigned VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val + rs1_val) >> 1
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vaadd_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vaadd_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector averaging add signed VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        rs1_val = xc.get_int_reg(rs1) & mask
        rs1_s = rs1_val - (2 * sign_bit if rs1_val & sign_bit else 0)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = (vs2_s + rs1_s) >> 1
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vclmul_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vclmul_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector carry-less multiply VX (simplified)
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        src1 = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            src2 = xc.read_vec_element(vs2, i, sew)
            result = 0
            for j in range(sew):
                if (src2 >> j) & 1:
                    result ^= src1 << j
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vclmulh_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vclmulh_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector carry-less multiply high VX (simplified)
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        src1 = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            src2 = xc.read_vec_element(vs2, i, sew)
            result = 0
            for j in range(1, sew):
                if (src2 >> j) & 1:
                    result ^= src1 >> (sew - j)
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vslide1up_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vslide1up_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector slide 1 up VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        for i in range(vl):
            if self.machInst.vm or elem_mask(xc.get_vreg(0), i):
                if i == 0:
                    xc.write_vec_element(vd, i, sew, rs1_val)
                else:
                    val = xc.read_vec_element(vs2, i - 1, sew)
                    xc.write_vec_element(vd, i, sew, val)

        return None


class Vslide1down_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vslide1down_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector slide 1 down VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        for i in range(vl):
            if self.machInst.vm or elem_mask(xc.get_vreg(0), i):
                if i == vl - 1:
                    xc.write_vec_element(vd, i, sew, rs1_val)
                else:
                    val = xc.read_vec_element(vs2, i + 1, sew)
                    xc.write_vec_element(vd, i, sew, val)

        return None


class Vmv_s_x(Instruction):
    # Instruction flags
    IsFloating = True
    IsVector = True
    # Operation class
    opClass = 'FloatAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmv_s_x', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector move scalar to element 0
        vd = VD(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        if vl > 0:
            rs1_val = xc.get_int_reg(rs1)
            mask = (1 << sew) - 1
            xc.write_vec_element(vd, 0, sew, rs1_val & mask)

        return None


class Vasubu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vasubu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector averaging subtract unsigned VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val - rs1_val) >> 1
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vasub_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vasub_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector averaging subtract signed VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        rs1_val = xc.get_int_reg(rs1) & mask
        rs1_s = rs1_val - (2 * sign_bit if rs1_val & sign_bit else 0)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = (vs2_s - rs1_s) >> 1
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vdivu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vdivu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unsigned divide VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if rs1_val == 0:
                result = mask
            else:
                result = vs2_val // rs1_val
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vdiv_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vdiv_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector signed divide VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        rs1_val = xc.get_int_reg(rs1) & mask
        rs1_s = rs1_val - (2 * sign_bit if rs1_val & sign_bit else 0)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            if rs1_s == 0:
                result = -1
            elif rs1_s == -1 and vs2_s == -sign_bit:
                result = -sign_bit
            else:
                result = vs2_s // rs1_s
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vremu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vremu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector unsigned remainder VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1) & ((1 << sew) - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if rs1_val == 0:
                result = vs2_val
            else:
                result = vs2_val % rs1_val
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vrem_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vrem_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector signed remainder VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        rs1_val = xc.get_int_reg(rs1) & mask
        rs1_s = rs1_val - (2 * sign_bit if rs1_val & sign_bit else 0)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            if rs1_s == 0:
                result = vs2_s
            elif rs1_s == -1 and vs2_s == -sign_bit:
                result = 0
            else:
                result = vs2_s % rs1_s
            xc.write_vec_element(vd, i, sew, result & mask)

        return None


class Vmulhu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmulhu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector multiply high unsigned VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = ((vs2_val * rs1_val) >> sew) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmul_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmul_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector multiply VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val * rs1_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmulhsu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmulhsu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector multiply high signed-unsigned VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        rs1_val = xc.get_int_reg(rs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = ((vs2_s * rs1_val) >> sew) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmulh_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmulh_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector multiply high signed VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        sign_bit = 1 << (sew - 1)
        rs1_val = xc.get_int_reg(rs1) & mask
        rs1_s = rs1_val - (2 * sign_bit if rs1_val & sign_bit else 0)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs2_s = vs2_val - (2 * sign_bit if vs2_val & sign_bit else 0)
            result = ((vs2_s * rs1_s) >> sew) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmadd_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmadd_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector multiply-add VX
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(vs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            result = (vs3_val * rs1_val + vs2_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vnmsub_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnmsub_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector negative multiply-subtract VX
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(vs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            result = (-(vs3_val * rs1_val) + vs2_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vmacc_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vmacc_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector multiply-accumulate VX
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(vs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            result = (vs2_val * rs1_val + vs3_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vnmsac_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vnmsac_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector negative multiply-accumulate VX
        vd = VD(self.machInst)
        vs1 = VS1(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        mask = (1 << sew) - 1
        rs1_val = xc.get_int_reg(vs1) & mask
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew)
            result = (-(vs2_val * rs1_val) + vs3_val) & mask
            xc.write_vec_element(vd, i, sew, result)

        return None


class Vwaddu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwaddu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening unsigned add VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val + rs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwadd_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwadd_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed add VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << sew)
            if rs1_val & sign_bit:
                rs1_val = rs1_val - (1 << sew)
            result = (vs2_val + rs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwsubu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwsubu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening unsigned sub VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val - rs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwsub_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwsub_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed sub VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << sew)
            if rs1_val & sign_bit:
                rs1_val = rs1_val - (1 << sew)
            result = (vs2_val - rs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwaddu_wx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwaddu_wx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening unsigned add WX (widened dest)
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            result = (vs2_val + rs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwadd_wx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwadd_wx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed add WX (widened dest)
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            if rs1_val & sign_bit:
                rs1_val = rs1_val - (1 << sew)
            sign_bit2 = 1 << (sew * 2 - 1)
            if vs2_val & sign_bit2:
                vs2_val = vs2_val - (1 << (sew * 2))
            result = (vs2_val + rs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwsubu_wx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwsubu_wx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening unsigned sub WX (widened dest)
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            result = (vs2_val - rs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwsub_wx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwsub_wx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed sub WX (widened dest)
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew * 2)
            if rs1_val & sign_bit:
                rs1_val = rs1_val - (1 << sew)
            sign_bit2 = 1 << (sew * 2 - 1)
            if vs2_val & sign_bit2:
                vs2_val = vs2_val - (1 << (sew * 2))
            result = (vs2_val - rs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwmulu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwmulu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening unsigned multiply VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            result = (vs2_val * rs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwmulsu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwmulsu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed-unsigned multiply VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << sew)
            result = (vs2_val * rs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwmul_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwmul_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed multiply VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << sew)
            if rs1_val & sign_bit:
                rs1_val = rs1_val - (1 << sew)
            result = (vs2_val * rs1_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwmaccu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwmaccu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening unsigned multiply-accumulate VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            vs3_val = xc.read_vec_element(vs3, i, sew * 2)
            result = (rs1_val * vs2_val + vs3_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwmacc_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwmacc_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed multiply-accumulate VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << sew)
            if rs1_val & sign_bit:
                rs1_val = rs1_val - (1 << sew)
            vs3_val = xc.read_vec_element(vs3, i, sew * 2)
            sign_bit2 = 1 << (sew * 2 - 1)
            if vs3_val & sign_bit2:
                vs3_val = vs3_val - (1 << (sew * 2))
            result = (rs1_val * vs2_val + vs3_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwmaccus_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwmaccus_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening unsigned-signed multiply-accumulate VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if vs2_val & sign_bit:
                vs2_val = vs2_val - (1 << sew)
            vs3_val = xc.read_vec_element(vs3, i, sew * 2)
            sign_bit2 = 1 << (sew * 2 - 1)
            if vs3_val & sign_bit2:
                vs3_val = vs3_val - (1 << (sew * 2))
            result = (rs1_val * vs2_val + vs3_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vwmaccsu_vx(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vwmaccsu_vx', machInst)

    def execute(self, xc=None, trace_data=None):

        # Vector widening signed-unsigned multiply-accumulate VX
        vd = VD(self.machInst)
        vs2 = VS2(self.machInst)
        vs3 = VS3(self.machInst)
        rs1 = RS1(self.machInst)
        vl = xc.get_vl()
        vtype = xc.get_vtype()
        sew = get_sew_from_vtype(vtype)
        rs1_val = xc.get_int_reg(rs1)
        mask = (1 << (sew * 2)) - 1
        sign_bit = 1 << (sew - 1)
        for i in range(vl):
            vs2_val = xc.read_vec_element(vs2, i, sew)
            if rs1_val & sign_bit:
                rs1_val = rs1_val - (1 << sew)
            vs3_val = xc.read_vec_element(vs3, i, sew * 2)
            sign_bit2 = 1 << (sew * 2 - 1)
            if vs3_val & sign_bit2:
                vs3_val = vs3_val - (1 << (sew * 2))
            result = (rs1_val * vs2_val + vs3_val) & mask
            xc.write_vec_element(vd, i, sew * 2, result)

        return None


class Vsetvli(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsetvli', machInst)

    def execute(self, xc=None, trace_data=None):

        rd_bits = RD(self.machInst)
        rs1_bits = RS1(self.machInst)
        requested_vl = xc.get_int_reg(RS1(self.machInst))
        requested_vtype = ZIMM_VSETVLI(self.machInst)
        old_vtype = xc.read_misc_reg(RiscvISA.MISCREG_VTYPE)
        vlmax = get_vlmax(old_vtype, 128)
        current_vl = xc.read_misc_reg(RiscvISA.MISCREG_VL)
        new_vtype_val = get_new_vtype(old_vtype, requested_vtype, 64)
        vlmax = get_vlmax(new_vtype_val, 128)
        new_vl = get_new_vl(current_vl, requested_vl, vlmax, rd_bits, rs1_bits)
        xc.set_int_reg(RD(self.machInst), new_vl)
        xc.write_misc_reg(RiscvISA.MISCREG_VL, new_vl)
        xc.write_misc_reg(RiscvISA.MISCREG_VTYPE, new_vtype_val)

        return None


class Vsetvl(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsetvl', machInst)

    def execute(self, xc=None, trace_data=None):

        rd_bits = RD(self.machInst)
        rs1_bits = RS1(self.machInst)
        requested_vl = xc.get_int_reg(RS1(self.machInst))
        requested_vtype = xc.get_int_reg(RS2(self.machInst))
        old_vtype = xc.read_misc_reg(RiscvISA.MISCREG_VTYPE)
        vlmax = get_vlmax(old_vtype, 128)
        current_vl = xc.read_misc_reg(RiscvISA.MISCREG_VL)
        new_vtype_val = get_new_vtype(old_vtype, requested_vtype, 64)
        vlmax = get_vlmax(new_vtype_val, 128)
        new_vl = get_new_vl(current_vl, requested_vl, vlmax, rd_bits, rs1_bits)
        xc.set_int_reg(RD(self.machInst), new_vl)
        xc.write_misc_reg(RiscvISA.MISCREG_VL, new_vl)
        xc.write_misc_reg(RiscvISA.MISCREG_VTYPE, new_vtype_val)

        return None


class Vsetivli(Instruction):
    # Instruction flags
    IsVector = True
    # Operation class
    opClass = 'SimdAddOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []

    def __init__(self, machInst):
        super().__init__('vsetivli', machInst)

    def execute(self, xc=None, trace_data=None):

        rd_bits = RD(self.machInst)
        rs1_bits = -1
        requested_vl = UIMM_VSETIVLI(self.machInst)
        requested_vtype = ZIMM_VSETIVLI(self.machInst)
        old_vtype = xc.read_misc_reg(RiscvISA.MISCREG_VTYPE)
        vlmax = get_vlmax(old_vtype, 128)
        current_vl = xc.read_misc_reg(RiscvISA.MISCREG_VL)
        new_vtype_val = get_new_vtype(old_vtype, requested_vtype, 64)
        vlmax = get_vlmax(new_vtype_val, 128)
        new_vl = get_new_vl(current_vl, requested_vl, vlmax, rd_bits, rs1_bits)
        xc.set_int_reg(RD(self.machInst), new_vl)
        xc.write_misc_reg(RiscvISA.MISCREG_VL, new_vl)
        xc.write_misc_reg(RiscvISA.MISCREG_VTYPE, new_vtype_val)

        return None


class Beq(Instruction):
    # Instruction flags
    IsBranch = True
    IsCondControl = True
    IsControl = True
    IsDirectControl = True
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'BRANCH'

    def __init__(self, machInst):
        super().__init__('beq', machInst)
        imm = 0
        imm = (BIMM12BITS4TO1(self.machInst) << 1) | (BIMM12BITS10TO5(self.machInst) << 5) | (BIMM12BIT11(self.machInst) << 11) | (IMMSIGN(self.machInst) << 12); imm = sext(imm, 13)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))
        PC = xc.get_pc()
        NPC = xc.get_npc()

        # Execute

        if rvSext(Rs1) == rvSext(Rs2):
            NPC = rvSext(PC + imm)
        else:
            NPC = rvSext(NPC)

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1
        PC = operands.pc_val
        NPC = operands.npc_val

        # Execute (using phased_code with xc refs replaced)

        if rvSext(Rs1) == rvSext(Rs2):
            NPC = rvSext(PC + imm)
        else:
            NPC = rvSext(NPC)

        # Construct and return result dataclass (new_npc for branches)
        return BranchResult(new_npc=NPC)

    # Optional: downstream can implement real PC state manipulation.
    def branch_target(self, pc: int) -> int:
        return pc + int(self.imm)

class Bne(Instruction):
    # Instruction flags
    IsBranch = True
    IsCondControl = True
    IsControl = True
    IsDirectControl = True
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'BRANCH'

    def __init__(self, machInst):
        super().__init__('bne', machInst)
        imm = 0
        imm = (BIMM12BITS4TO1(self.machInst) << 1) | (BIMM12BITS10TO5(self.machInst) << 5) | (BIMM12BIT11(self.machInst) << 11) | (IMMSIGN(self.machInst) << 12); imm = sext(imm, 13)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))
        PC = xc.get_pc()
        NPC = xc.get_npc()

        # Execute

        if rvSext(Rs1) != rvSext(Rs2):
            NPC = rvSext(PC + imm)
        else:
            NPC = rvSext(NPC)

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1
        PC = operands.pc_val
        NPC = operands.npc_val

        # Execute (using phased_code with xc refs replaced)

        if rvSext(Rs1) != rvSext(Rs2):
            NPC = rvSext(PC + imm)
        else:
            NPC = rvSext(NPC)

        # Construct and return result dataclass (new_npc for branches)
        return BranchResult(new_npc=NPC)

    # Optional: downstream can implement real PC state manipulation.
    def branch_target(self, pc: int) -> int:
        return pc + int(self.imm)

class Blt(Instruction):
    # Instruction flags
    IsBranch = True
    IsCondControl = True
    IsControl = True
    IsDirectControl = True
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'BRANCH'

    def __init__(self, machInst):
        super().__init__('blt', machInst)
        imm = 0
        imm = (BIMM12BITS4TO1(self.machInst) << 1) | (BIMM12BITS10TO5(self.machInst) << 5) | (BIMM12BIT11(self.machInst) << 11) | (IMMSIGN(self.machInst) << 12); imm = sext(imm, 13)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_dword(xc.get_int_reg(RS2(self.machInst)))
        PC = xc.get_pc()
        NPC = xc.get_npc()

        # Execute

        if rvSext(Rs1) < rvSext(Rs2):
            NPC = rvSext(PC + imm)
        else:
            NPC = rvSext(NPC)

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)
        Rs2 = signed_dword(operands.src_val_1)
        PC = operands.pc_val
        NPC = operands.npc_val

        # Execute (using phased_code with xc refs replaced)

        if rvSext(Rs1) < rvSext(Rs2):
            NPC = rvSext(PC + imm)
        else:
            NPC = rvSext(NPC)

        # Construct and return result dataclass (new_npc for branches)
        return BranchResult(new_npc=NPC)

    # Optional: downstream can implement real PC state manipulation.
    def branch_target(self, pc: int) -> int:
        return pc + int(self.imm)

class Bge(Instruction):
    # Instruction flags
    IsBranch = True
    IsCondControl = True
    IsControl = True
    IsDirectControl = True
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'BRANCH'

    def __init__(self, machInst):
        super().__init__('bge', machInst)
        imm = 0
        imm = (BIMM12BITS4TO1(self.machInst) << 1) | (BIMM12BITS10TO5(self.machInst) << 5) | (BIMM12BIT11(self.machInst) << 11) | (IMMSIGN(self.machInst) << 12); imm = sext(imm, 13)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
        Rs2 = signed_dword(xc.get_int_reg(RS2(self.machInst)))
        PC = xc.get_pc()
        NPC = xc.get_npc()

        # Execute

        if rvSext(Rs1) >= rvSext(Rs2):
            NPC = rvSext(PC + imm)
        else:
            NPC = rvSext(NPC)

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_dword(operands.src_val_0)
        Rs2 = signed_dword(operands.src_val_1)
        PC = operands.pc_val
        NPC = operands.npc_val

        # Execute (using phased_code with xc refs replaced)

        if rvSext(Rs1) >= rvSext(Rs2):
            NPC = rvSext(PC + imm)
        else:
            NPC = rvSext(NPC)

        # Construct and return result dataclass (new_npc for branches)
        return BranchResult(new_npc=NPC)

    # Optional: downstream can implement real PC state manipulation.
    def branch_target(self, pc: int) -> int:
        return pc + int(self.imm)

class Bltu(Instruction):
    # Instruction flags
    IsBranch = True
    IsCondControl = True
    IsControl = True
    IsDirectControl = True
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'BRANCH'

    def __init__(self, machInst):
        super().__init__('bltu', machInst)
        imm = 0
        imm = (BIMM12BITS4TO1(self.machInst) << 1) | (BIMM12BITS10TO5(self.machInst) << 5) | (BIMM12BIT11(self.machInst) << 11) | (IMMSIGN(self.machInst) << 12); imm = sext(imm, 13)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))
        PC = xc.get_pc()
        NPC = xc.get_npc()

        # Execute

        if Rs1 & 0xFFFFFFFFFFFFFFFF < Rs2 & 0xFFFFFFFFFFFFFFFF:
            NPC = rvSext(PC + imm)
        else:
            NPC = rvSext(NPC)

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1
        PC = operands.pc_val
        NPC = operands.npc_val

        # Execute (using phased_code with xc refs replaced)

        if Rs1 & 0xFFFFFFFFFFFFFFFF < Rs2 & 0xFFFFFFFFFFFFFFFF:
            NPC = rvSext(PC + imm)
        else:
            NPC = rvSext(NPC)

        # Construct and return result dataclass (new_npc for branches)
        return BranchResult(new_npc=NPC)

    # Optional: downstream can implement real PC state manipulation.
    def branch_target(self, pc: int) -> int:
        return pc + int(self.imm)

class Bgeu(Instruction):
    # Instruction flags
    IsBranch = True
    IsCondControl = True
    IsControl = True
    IsDirectControl = True
    IsInteger = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'BRANCH'

    def __init__(self, machInst):
        super().__init__('bgeu', machInst)
        imm = 0
        imm = (BIMM12BITS4TO1(self.machInst) << 1) | (BIMM12BITS10TO5(self.machInst) << 5) | (BIMM12BIT11(self.machInst) << 11) | (IMMSIGN(self.machInst) << 12); imm = sext(imm, 13)
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))
        PC = xc.get_pc()
        NPC = xc.get_npc()

        # Execute

        if (Rs1 & 0xFFFFFFFFFFFFFFFF) >= (Rs2 & 0xFFFFFFFFFFFFFFFF):
            NPC = rvSext(PC + imm)
        else:
            NPC = rvSext(NPC)

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1
        PC = operands.pc_val
        NPC = operands.npc_val

        # Execute (using phased_code with xc refs replaced)

        if (Rs1 & 0xFFFFFFFFFFFFFFFF) >= (Rs2 & 0xFFFFFFFFFFFFFFFF):
            NPC = rvSext(PC + imm)
        else:
            NPC = rvSext(NPC)

        # Construct and return result dataclass (new_npc for branches)
        return BranchResult(new_npc=NPC)

    # Optional: downstream can implement real PC state manipulation.
    def branch_target(self, pc: int) -> int:
        return pc + int(self.imm)

class Jalr(Instruction):
    # Instruction flags
    IsControl = True
    IsIndirectControl = True
    IsInteger = True
    IsJump = True
    IsUncondControl = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'JUMP_JALR'

    def __init__(self, machInst):
        super().__init__('jalr', machInst)
        imm = 0
        imm = sext(IMM12(self.machInst), 12);
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        NPC = xc.get_npc()

        # Execute

        Rd = rvSext(NPC)
        NPC = rvSext((imm + Rs1) & ~0x1)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        NPC = operands.npc_val

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(NPC)
        NPC = rvSext((imm + Rs1) & ~0x1)

        # Construct and return result dataclass
        return JumpJalrResult(result_0=Rd, new_npc=NPC)

    def branch_target(self, pc: int, rs1_val: int | None = None) -> int:
        if rs1_val is None:
            return pc + int(self.imm)
        return (int(rs1_val) + int(self.imm)) & ~1

class Jal(Instruction):
    # Instruction flags
    IsControl = True
    IsDirectControl = True
    IsInteger = True
    IsJump = True
    IsUncondControl = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['RD']
    # Instruction category
    category = 'JUMP_JAL'

    def __init__(self, machInst):
        super().__init__('jal', machInst)
        imm = 0

        imm = (UJIMMBITS10TO1(self.machInst) << 1) | (UJIMMBIT11(self.machInst) << 11) | (UJIMMBITS19TO12(self.machInst) << 12) | (IMMSIGN(self.machInst) << 20)
        imm = sext(imm, 21)

        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
        PC = xc.get_pc()
        NPC = xc.get_npc()

        # Execute

        Rd = rvSext(NPC)
        NPC = rvSext(PC + imm)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        PC = operands.pc_val
        NPC = operands.npc_val

        # Execute (using phased_code with xc refs replaced)

        Rd = rvSext(NPC)
        NPC = rvSext(PC + imm)

        # Construct and return result dataclass (new_npc for branches)
        return JumpJalResult(result_0=Rd, new_npc=NPC)

    # Optional: downstream can implement real PC state manipulation.
    def branch_target(self, pc: int) -> int:
        return pc + int(self.imm)

class Ecall(Instruction):
    # Instruction flags
    IsControl = True
    IsNonSpeculative = True
    IsSerializeAfter = True
    IsSyscall = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('ecall', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        # Environment call - simplified for Python
        new_pc, cause = xc.do_ecall()
        NPC = new_pc

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # Environment call - simplified for Python
        new_pc, cause = xc.do_ecall()
        NPC = new_pc

        # Construct and return result dataclass
        return SystemPrivResult(new_npc=NPC)


class Ebreak(Instruction):
    # Instruction flags
    IsControl = True
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('ebreak', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        # Breakpoint - simplified for Python
        new_pc, cause = xc.do_ebreak()
        NPC = new_pc

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # Breakpoint - simplified for Python
        new_pc, cause = xc.do_ebreak()
        NPC = new_pc

        # Construct and return result dataclass
        return SystemPrivResult(new_npc=NPC)


class Sret(Instruction):
    # Instruction flags
    IsControl = True
    IsNonSpeculative = True
    IsReturn = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('sret', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        # Return from supervisor trap
        NPC = xc.do_sret()

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # Return from supervisor trap
        NPC = xc.do_sret()

        # Construct and return result dataclass
        return SystemPrivResult(new_npc=NPC)


class Wfi(Instruction):
    # Instruction flags
    IsNonSpeculative = True
    IsQuiesce = True
    IsSerializeAfter = True
    IsSquashAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('wfi', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        # Wait for interrupt - simplified as no-op for Python
        xc.do_wfi()

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # Wait for interrupt - simplified as no-op for Python
        xc.do_wfi()

        # Construct and return result dataclass
        return SystemPrivResult()


class Sfence_vma(Instruction):
    # Instruction flags
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('sfence_vma', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        # SFENCE.VMA - memory fence for VM(self.machInst) (simplified)
        xc.do_fence(0xF, 0xF, 0)

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # SFENCE.VMA - memory fence for VM(self.machInst) (simplified)
        xc.do_fence(0xF, 0xF, 0)

        # Construct and return result dataclass
        return SystemPrivResult()


class Sinval_vvma(Instruction):
    # Instruction flags
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('sinval_vvma', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        # SINVAL.VVMA - simplified
        pass

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # SINVAL.VVMA - simplified
        pass

        # Construct and return result dataclass
        return SystemPrivResult()


class Sfence_w_inval(Instruction):
    # Instruction flags
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('sfence_w_inval', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        # SFENCE.W.INVAL - simplified
        pass

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # SFENCE.W.INVAL - simplified
        pass

        # Construct and return result dataclass
        return SystemPrivResult()


class Sfence_inval_ir(Instruction):
    # Instruction flags
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('sfence_inval_ir', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        # SFENCE.INVAL.IR - simplified
        pass

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # SFENCE.INVAL.IR - simplified
        pass

        # Construct and return result dataclass
        return SystemPrivResult()


class Hfence_vvma(Instruction):
    # Instruction flags
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('hfence_vvma', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        # HFENCE.VVMA - hypervisor fence (simplified)
        xc.do_fence(0xF, 0xF, 0)

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # HFENCE.VVMA - hypervisor fence (simplified)
        xc.do_fence(0xF, 0xF, 0)

        # Construct and return result dataclass
        return SystemPrivResult()


class Hinval_vvma(Instruction):
    # Instruction flags
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('hinval_vvma', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        # HINVAL.VVMA - simplified
        pass

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # HINVAL.VVMA - simplified
        pass

        # Construct and return result dataclass
        return SystemPrivResult()


class Mret(Instruction):
    # Instruction flags
    IsControl = True
    IsNonSpeculative = True
    IsReturn = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('mret', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        # Return from machine trap
        NPC = xc.do_mret()

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # Return from machine trap
        NPC = xc.do_mret()

        # Construct and return result dataclass
        return SystemPrivResult(new_npc=NPC)


class Mnret(Instruction):
    # Instruction flags
    IsControl = True
    IsNonSpeculative = True
    IsReturn = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('mnret', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        # MNRET - Return from Machine Non-Maskable Interrupt
        # Simplified for Python backend (smrnmi extension assumed enabled)
        if xc.readMiscReg(MISCREG_PRV) != RiscvISA.PRV_M:
            raise IllegalInstFault(
                        "mnret at lower privilege", self.machInst)
        else:
            nstatus = xc.readMiscReg(MISCREG_MNSTATUS)
            status = xc.readMiscReg(MISCREG_STATUS)
            # MNSTATUS fields: mnpp [1:0], mnpv [2], nmie [3]
            mnpp = nstatus & 0x3
            mnpv = (nstatus >> 2) & 0x1
            # Update PRV to mnpp
            xc.setMiscReg(MISCREG_PRV, mnpp)
            if mnpp != RiscvISA.PRV_M:
                # Clear MPRV in STATUS if returning to lower privilege
                status = status & ~(1 << 17)
            # Set NMIE=1, MNPP=PRV_U (0)
            nstatus = (nstatus & ~0x8) | 0x8  # nmie = 1
            nstatus = (nstatus & ~0x3) | RiscvISA.PRV_U  # mnpp = PRV_U
            xc.setMiscReg(MISCREG_MNSTATUS, nstatus)
            xc.setMiscReg(MISCREG_STATUS, status)
            NPC = rvSext(xc.readMiscReg(MISCREG_MNEPC))

        # Write destination operands
        xc.set_npc(NPC)

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        # MNRET - Return from Machine Non-Maskable Interrupt
        # Simplified for Python backend (smrnmi extension assumed enabled)
        if xc.readMiscReg(MISCREG_PRV) != RiscvISA.PRV_M:
            raise IllegalInstFault(
                        "mnret at lower privilege", self.machInst)
        else:
            nstatus = xc.readMiscReg(MISCREG_MNSTATUS)
            status = xc.readMiscReg(MISCREG_STATUS)
            # MNSTATUS fields: mnpp [1:0], mnpv [2], nmie [3]
            mnpp = nstatus & 0x3
            mnpv = (nstatus >> 2) & 0x1
            # Update PRV to mnpp
            xc.setMiscReg(MISCREG_PRV, mnpp)
            if mnpp != RiscvISA.PRV_M:
                # Clear MPRV in STATUS if returning to lower privilege
                status = status & ~(1 << 17)
            # Set NMIE=1, MNPP=PRV_U (0)
            nstatus = (nstatus & ~0x8) | 0x8  # nmie = 1
            nstatus = (nstatus & ~0x3) | RiscvISA.PRV_U  # mnpp = PRV_U
            xc.setMiscReg(MISCREG_MNSTATUS, nstatus)
            xc.setMiscReg(MISCREG_STATUS, status)
            NPC = rvSext(xc.readMiscReg(MISCREG_MNEPC))

        # Construct and return result dataclass
        return SystemPrivResult(new_npc=NPC)


class Hfence_gvma(Instruction):
    # Instruction flags
    IsInteger = True
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('hfence_gvma', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        # Execute

        # HFENCE.GVMA - Hypervisor Fence Guest Virtual Memory Attribute
        # Simplified for Python backend (no MMU demapPage)
        pm = xc.readMiscReg(MISCREG_PRV)
        status = xc.readMiscReg(MISCREG_STATUS)
        misa = xc.readMiscReg(MISCREG_ISA)

        # Check RVH bit (bit 7) in MISA
        if not (misa & (1 << 7)):
            raise IllegalInstFault(
                            "hfence needs RVH",
                            self.machInst)
        # Check TVM bit (bit 20) in STATUS
        tvm = (status >> 20) & 0x1
        if pm < PRV_S or (pm == PRV_S and tvm == 1):
            raise IllegalInstFault(
                        "hfence in U or TVM on",
                        self.machInst)
        # MMU demapPage not available in Python backend
        # xc.tcBase().getMMUPtr().demapPage(Rs1, Rs2)
        pass  # Fence operation is implicit


        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        # Execute (using phased_code with xc refs replaced)

        # HFENCE.GVMA - Hypervisor Fence Guest Virtual Memory Attribute
        # Simplified for Python backend (no MMU demapPage)
        pm = xc.readMiscReg(MISCREG_PRV)
        status = xc.readMiscReg(MISCREG_STATUS)
        misa = xc.readMiscReg(MISCREG_ISA)

        # Check RVH bit (bit 7) in MISA
        if not (misa & (1 << 7)):
            raise IllegalInstFault(
                            "hfence needs RVH",
                            self.machInst)
        # Check TVM bit (bit 20) in STATUS
        tvm = (status >> 20) & 0x1
        if pm < PRV_S or (pm == PRV_S and tvm == 1):
            raise IllegalInstFault(
                        "hfence in U or TVM on",
                        self.machInst)
        # MMU demapPage not available in Python backend
        # xc.tcBase().getMMUPtr().demapPage(Rs1, Rs2)
        pass  # Fence operation is implicit


        # Construct and return result dataclass
        return SystemPrivResult()


class Hinval_gvma(Instruction):
    # Instruction flags
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'SYSTEM_PRIV'

    def __init__(self, machInst):
        super().__init__('hinval_gvma', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        warn("hinval_gvma unimplemented")

        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        warn("hinval_gvma unimplemented")

        # Construct and return result dataclass
        return SystemPrivResult()


class Csrrw(Instruction):
    # Instruction flags
    IsInteger = True
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'CSR'

    def __init__(self, machInst):
        super().__init__('csrrw', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        csr_num = bits(self.machInst, 31, 20)
        # Read CSR with validation (checks privilege, existence, etc.)
        data = xc.read_csr(csr_num)
        Rd = rvSext(data)
        data = Rs1 & 0xFFFFFFFFFFFFFFFF
        # Write CSR with validation
        xc.write_csr(csr_num, data)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        csr_num = bits(self.machInst, 31, 20)
        # Read CSR with validation (checks privilege, existence, etc.)
        data = xc.read_csr(csr_num)
        Rd = rvSext(data)
        data = Rs1 & 0xFFFFFFFFFFFFFFFF
        # Write CSR with validation
        xc.write_csr(csr_num, data)

        # Construct and return result dataclass
        return CsrResult(result_0=Rd)


class Csrrs(Instruction):
    # Instruction flags
    IsInteger = True
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'CSR'

    def __init__(self, machInst):
        super().__init__('csrrs', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        csr_num = bits(self.machInst, 31, 20)
        data = xc.read_csr(csr_num)
        Rd = rvSext(data)
        data = data | Rs1 & 0xFFFFFFFFFFFFFFFF
        xc.write_csr(csr_num, data)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        csr_num = bits(self.machInst, 31, 20)
        data = xc.read_csr(csr_num)
        Rd = rvSext(data)
        data = data | Rs1 & 0xFFFFFFFFFFFFFFFF
        xc.write_csr(csr_num, data)

        # Construct and return result dataclass
        return CsrResult(result_0=Rd)


class Csrrc(Instruction):
    # Instruction flags
    IsInteger = True
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'CSR'

    def __init__(self, machInst):
        super().__init__('csrrc', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        # Execute

        csr_num = bits(self.machInst, 31, 20)
        data = xc.read_csr(csr_num)
        Rd = rvSext(data)
        data = data & ~Rs1 & 0xFFFFFFFFFFFFFFFF
        xc.write_csr(csr_num, data)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass
        Rs1 = operands.src_val_0

        # Execute (using phased_code with xc refs replaced)

        csr_num = bits(self.machInst, 31, 20)
        data = xc.read_csr(csr_num)
        Rd = rvSext(data)
        data = data & ~Rs1 & 0xFFFFFFFFFFFFFFFF
        xc.write_csr(csr_num, data)

        # Construct and return result dataclass
        return CsrResult(result_0=Rd)


class Csrrwi(Instruction):
    # Instruction flags
    IsInteger = True
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['RD']
    # Instruction category
    category = 'CSR'

    def __init__(self, machInst):
        super().__init__('csrrwi', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        csr_num = bits(self.machInst, 31, 20)
        data = xc.read_csr(csr_num)
        Rd = rvSext(data)
        data = CSRIMMrvSext(self.machInst)
        xc.write_csr(csr_num, data)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        csr_num = bits(self.machInst, 31, 20)
        data = xc.read_csr(csr_num)
        Rd = rvSext(data)
        data = CSRIMMrvSext(self.machInst)
        xc.write_csr(csr_num, data)

        # Construct and return result dataclass
        return CsrResult(result_0=Rd)


class Csrrsi(Instruction):
    # Instruction flags
    IsInteger = True
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['RD']
    # Instruction category
    category = 'CSR'

    def __init__(self, machInst):
        super().__init__('csrrsi', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        csr_num = bits(self.machInst, 31, 20)
        data = xc.read_csr(csr_num)
        Rd = rvSext(data)
        data = data | rvSext(CSRIMM(self.machInst))
        xc.write_csr(csr_num, data)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        csr_num = bits(self.machInst, 31, 20)
        data = xc.read_csr(csr_num)
        Rd = rvSext(data)
        data = data | rvSext(CSRIMM(self.machInst))
        xc.write_csr(csr_num, data)

        # Construct and return result dataclass
        return CsrResult(result_0=Rd)


class Csrrci(Instruction):
    # Instruction flags
    IsInteger = True
    IsNonSpeculative = True
    IsSerializeAfter = True
    # Operation class
    opClass = 'No_OpClass'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = ['RD']
    # Instruction category
    category = 'CSR'

    def __init__(self, machInst):
        super().__init__('csrrci', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute

        csr_num = bits(self.machInst, 31, 20)
        data = xc.read_csr(csr_num)
        Rd = rvSext(data)
        data = data & ~rvSext(CSRIMM(self.machInst))
        xc.write_csr(csr_num, data)

        # Write destination operands
        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)

        csr_num = bits(self.machInst, 31, 20)
        data = xc.read_csr(csr_num)
        Rd = rvSext(data)
        data = data & ~rvSext(CSRIMM(self.machInst))
        xc.write_csr(csr_num, data)

        # Construct and return result dataclass
        return CsrResult(result_0=Rd)


class Hlv_b(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('hlv_b', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = 0
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 8)

        Rd = Mem

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = 0
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Hlv_bu(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('hlv_bu', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = 0
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 8)

        Rd = Mem

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = 0
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Hsv_b(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('hsv_b', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = 0
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        EA = rvSext(Rs1 + offset)

        Mem = Rs2

        xc.mem_write(EA, 1, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        EA = 0
        offset = 0
        EA = rvSext(Rs1 + offset)
        store_data = Rs2
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Hlv_h(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('hlv_h', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = 0
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 8)

        Rd = Mem

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = 0
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Hlv_hu(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('hlv_hu', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = 0
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 8)

        Rd = Mem

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = 0
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Hlvx_hu(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('hlvx_hu', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = 0
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 8)

        Rd = Mem

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = 0
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Hsv_h(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('hsv_h', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = 0
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        EA = rvSext(Rs1 + offset)

        Mem = Rs2

        xc.mem_write(EA, 2, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        EA = 0
        offset = 0
        EA = rvSext(Rs1 + offset)
        store_data = Rs2
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Hlv_w(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('hlv_w', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = 0
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 8)

        Rd = Mem

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = 0
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Hlv_wu(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('hlv_wu', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = 0
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 8)

        Rd = Mem

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = 0
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Hlvx_wu(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('hlvx_wu', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = 0
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 8)

        Rd = Mem

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = 0
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Hsv_w(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('hsv_w', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = 0
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        EA = rvSext(Rs1 + offset)

        Mem = Rs2

        xc.mem_write(EA, 4, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        EA = 0
        offset = 0
        EA = rvSext(Rs1 + offset)
        store_data = Rs2
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class Hlv_d(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    # Operation class
    opClass = 'MemReadOp'
    # Register operand counts
    numSrcRegs = 1
    numDestRegs = 1
    # Register index specifications
    srcRegSpecs = ['RS1']
    destRegSpecs = ['RD']
    # Instruction category
    category = 'LSU_INT_LOAD'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('hlv_d', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = 0
        Rs1 = xc.get_int_reg(RS1(self.machInst))

        EA = rvSext(Rs1 + offset)
        Mem = xc.mem_read(EA, 8)

        Rd = Mem

        xc.set_int_reg(RD(self.machInst), Rd)

        return None

    def compute(self, operands):
        # Phase B: compute effective address only
        Rs1 = operands.src_val_0

        EA = 0
        offset = 0
        EA = rvSext(Rs1 + offset)
        result = LsuEaResult(eff_addr=EA)
        return result


class Hsv_d(Instruction):
    # Instruction flags
    IsInteger = True
    IsLoad = True
    IsStore = True
    # Operation class
    opClass = 'MemWriteOp'
    # Register operand counts
    numSrcRegs = 2
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = ['RS1', 'RS2']
    destRegSpecs = []
    # Instruction category
    category = 'LSU_INT_STORE'
    # Memory access size (bytes)
    mem_size = 8

    def __init__(self, machInst):
        super().__init__('hsv_d', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
        offset = 0
        Rs1 = xc.get_int_reg(RS1(self.machInst))
        Rs2 = xc.get_int_reg(RS2(self.machInst))

        EA = rvSext(Rs1 + offset)

        Mem = Rs2

        xc.mem_write(EA, 8, Mem)


        return None

    def compute(self, operands):
        # Phase B: compute EA + capture store data (no mem_write)
        Rs1 = operands.src_val_0
        Rs2 = operands.src_val_1

        EA = 0
        offset = 0
        EA = rvSext(Rs1 + offset)
        store_data = Rs2
        result = LsuStoreComputeResult(eff_addr=EA, store_data=store_data)
        return result


class M5Op(Instruction):
    # Instruction flags
    pass  # No flags
    # Operation class
    opClass = 'IntAluOp'
    # Register operand counts
    numSrcRegs = 0
    numDestRegs = 0
    # Register index specifications
    srcRegSpecs = []
    destRegSpecs = []
    # Instruction category
    category = 'PSEUDO_OP'

    def __init__(self, machInst):
        super().__init__('M5Op', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands

        # Execute
        # M5Op - gem5 pseudo-instruction (no-op in Python backend)
        # Write destination operands

        return None

    def compute(self, operands):
        # Read from operand dataclass

        # Execute (using phased_code with xc refs replaced)
        # M5Op - gem5 pseudo-instruction (no-op in Python backend)
        # Construct and return result dataclass
        return IntAluRRResult()

