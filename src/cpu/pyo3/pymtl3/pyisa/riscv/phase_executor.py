# phase_executor.py — Three-phase execution dispatcher
#
# Phase A: read_operands(inst, xc) → CategoryOperands
# Phase B: inst.compute(operands) → CategoryResult
# Phase B2 (LSU only): mem_access(xc, result, inst) → CategoryResult
# Phase C: write_results(inst, xc, result) → None

from enum import IntEnum

from .phase_dataclasses import (  # Operand dataclasses; Result dataclasses; Extracted result for FUPool/fu_complete integration
    BranchOperands,
    BranchResult,
    CsrOperands,
    CsrResult,
    ExtractedResult,
    FpuCompareOperands,
    FpuCompareResult,
    FpuFliOperands,
    FpuFliResult,
    FpuFloatToIntOperands,
    FpuFloatToIntResult,
    FpuFMAOperands,
    FpuFMAResult,
    FpuIntToFloatOperands,
    FpuIntToFloatResult,
    FpuRIOperands,
    FpuRIResult,
    FpuRROperands,
    FpuRRResult,
    IntAluCmMVSAOperands,
    IntAluCmMVSAResult,
    IntAluRIOperands,
    IntAluRIResult,
    IntAluRROperands,
    IntAluRRResult,
    JumpCJOperands,
    JumpCJResult,
    JumpCJROperands,
    JumpCJRResult,
    JumpCmJaltOperands,
    JumpCmJaltResult,
    JumpJalOperands,
    JumpJalResult,
    JumpJalrOperands,
    JumpJalrResult,
    LsuAtomicOperands,
    LsuAtomicResult,
    LsuCboOperands,
    LsuCboResult,
    LsuCmPushPopRetOperands,
    LsuCmPushPopRetResult,
    LsuEaResult,
    LsuFloatLoadOperands,
    LsuFloatLoadResult,
    LsuFloatStoreOperands,
    LsuFloatStoreResult,
    LsuIntLoadOperands,
    LsuIntLoadResult,
    LsuIntStoreOperands,
    LsuIntStoreResult,
    LsuLrScOperands,
    LsuLrScResult,
    LsuPrefetchOperands,
    LsuPrefetchResult,
    LuiAuipcOperands,
    LuiAuipcResult,
    SystemFenceIOperands,
    SystemFenceIResult,
    SystemFenceOperands,
    SystemFenceResult,
    SystemMiscStubOperands,
    SystemMiscStubResult,
    SystemPrivOperands,
    SystemPrivResult,
    SystemVsetvlOperands,
    SystemVsetvlResult,
    VecAluVVOperands,
    VecAluVVResult,
    VecAluVXOperands,
    VecAluVXResult,
    VecExtractToScalarOperands,
    VecExtractToScalarResult,
    VecLsuStubOperands,
    VecLsuStubResult,
    VecLsuUnitStrideLoadOperands,
    VecLsuUnitStrideLoadResult,
    VecLsuUnitStrideStoreOperands,
    VecLsuUnitStrideStoreResult,
    VecMaskOperands,
    VecMaskResult,
    VecScalarMoveOperands,
    VecScalarMoveResult,
    VecWholeRegMoveOperands,
    VecWholeRegMoveResult,
)

# ============================================================
# InstructionCategory enum (kept for backward compatibility)
# ============================================================


class InstructionCategory(IntEnum):
    """Instruction category based on operand signature."""

    INT_ALU_RR = 1
    INT_ALU_RI = 2
    LSU_INT_LOAD = 3
    LSU_INT_STORE = 4
    FPU_RR = 5
    FPU_RI = 6
    FPU_FMA = 7
    FPU_COMPARE = 8
    FPU_FLOAT_TO_INT = 9
    FPU_INT_TO_FLOAT = 10
    LSU_FLOAT_LOAD = 11
    LSU_FLOAT_STORE = 12
    LSU_ATOMIC = 13
    LSU_LR_SC = 14
    BRANCH = 15
    JUMP_JAL = 16
    JUMP_JALR = 17
    JUMP_CJ = 18
    JUMP_CJR = 19
    LUI_AUIPC = 20
    CSR = 21
    SYSTEM_PRIV = 22
    SYSTEM_FENCE = 23
    SYSTEM_FENCE_I = 24
    VEC_ALU_VV = 25
    VEC_ALU_VX = 26
    VEC_MASK = 27
    VEC_LSU_UNIT_STRIDE_LOAD = 28
    VEC_LSU_UNIT_STRIDE_STORE = 29
    UNKNOWN = 99


# Map category string to enum (for backward compat)
_CATEGORY_STR_TO_ENUM = {
    "INT_ALU_RR": InstructionCategory.INT_ALU_RR,
    "INT_ALU_RI": InstructionCategory.INT_ALU_RI,
    "LSU_INT_LOAD": InstructionCategory.LSU_INT_LOAD,
    "LSU_INT_STORE": InstructionCategory.LSU_INT_STORE,
    "FPU_RR": InstructionCategory.FPU_RR,
    "FPU_RI": InstructionCategory.FPU_RI,
    "FPU_FMA": InstructionCategory.FPU_FMA,
    "FPU_COMPARE": InstructionCategory.FPU_COMPARE,
    "FPU_FLOAT_TO_INT": InstructionCategory.FPU_FLOAT_TO_INT,
    "FPU_INT_TO_FLOAT": InstructionCategory.FPU_INT_TO_FLOAT,
    "LSU_FLOAT_LOAD": InstructionCategory.LSU_FLOAT_LOAD,
    "LSU_FLOAT_STORE": InstructionCategory.LSU_FLOAT_STORE,
    "LSU_ATOMIC": InstructionCategory.LSU_ATOMIC,
    "LSU_LR_SC": InstructionCategory.LSU_LR_SC,
    "BRANCH": InstructionCategory.BRANCH,
    "JUMP_JAL": InstructionCategory.JUMP_JAL,
    "JUMP_JALR": InstructionCategory.JUMP_JALR,
    "JUMP_CJ": InstructionCategory.JUMP_CJ,
    "JUMP_CJR": InstructionCategory.JUMP_CJR,
    "LUI_AUIPC": InstructionCategory.LUI_AUIPC,
    "CSR": InstructionCategory.CSR,
    "SYSTEM_PRIV": InstructionCategory.SYSTEM_PRIV,
    "SYSTEM_FENCE": InstructionCategory.SYSTEM_FENCE,
    "SYSTEM_FENCE_I": InstructionCategory.SYSTEM_FENCE_I,
    "VEC_ALU_VV": InstructionCategory.VEC_ALU_VV,
    "VEC_ALU_VX": InstructionCategory.VEC_ALU_VX,
    "VEC_MASK": InstructionCategory.VEC_MASK,
    "VEC_LSU_UNIT_STRIDE_LOAD": InstructionCategory.VEC_LSU_UNIT_STRIDE_LOAD,
    "VEC_LSU_UNIT_STRIDE_STORE": InstructionCategory.VEC_LSU_UNIT_STRIDE_STORE,
}


def get_instruction_category(inst):
    """Get the instruction category from the generated category attribute."""
    cat_str = getattr(inst, "category", None)
    if cat_str is None:
        return InstructionCategory.UNKNOWN
    return _CATEGORY_STR_TO_ENUM.get(cat_str, InstructionCategory.UNKNOWN)


# ============================================================
# Phase A: Read Operands
# ============================================================


def _read_int_alu_rr(inst, xc):
    src_val_1 = 0
    if inst.numSrcRegs > 1:
        src_val_1 = xc.get_int_reg(inst.get_src_reg_idx(1))
    return IntAluRROperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
        src_val_1=src_val_1,
    )


def _read_int_alu_ri(inst, xc):
    return IntAluRIOperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
        imm=inst.imm,
    )


def _read_lui_auipc(inst, xc):
    return LuiAuipcOperands(
        pc_val=xc.get_pc(),
        imm=inst.imm,
    )


def _read_lsu_int_load(inst, xc):
    return LsuIntLoadOperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
    )


def _read_lsu_int_store(inst, xc):
    return LsuIntStoreOperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
        src_val_1=xc.get_int_reg(inst.get_src_reg_idx(1)),
    )


def _read_lsu_float_load(inst, xc):
    return LsuFloatLoadOperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
    )


def _read_lsu_float_store(inst, xc):
    return LsuFloatStoreOperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
        src_val_1=xc.get_float_reg(inst.get_src_reg_idx(1)),
    )


def _read_lsu_atomic(inst, xc):
    return LsuAtomicOperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
        src_val_1=xc.get_int_reg(inst.get_src_reg_idx(1)),
    )


def _read_lsu_lr_sc(inst, xc):
    return LsuLrScOperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
        src_val_1=(
            xc.get_int_reg(inst.get_src_reg_idx(1))
            if inst.numSrcRegs > 1
            else 0
        ),
    )


def _read_fpu_rr(inst, xc):
    return FpuRROperands(
        src_val_0=xc.get_float_reg(inst.get_src_reg_idx(0)),
        src_val_1=xc.get_float_reg(inst.get_src_reg_idx(1)),
        frm=xc.read_csr(0x002) & 0x7,
    )


def _read_fpu_ri(inst, xc):
    return FpuRIOperands(
        src_val_0=xc.get_float_reg(inst.get_src_reg_idx(0)),
        frm=xc.read_csr(0x002) & 0x7,
    )


def _read_fpu_fma(inst, xc):
    return FpuFMAOperands(
        src_val_0=xc.get_float_reg(inst.get_src_reg_idx(0)),
        src_val_1=xc.get_float_reg(inst.get_src_reg_idx(1)),
        src_val_2=xc.get_float_reg(inst.get_src_reg_idx(2)),
        frm=xc.read_csr(0x002) & 0x7,
    )


def _read_fpu_compare(inst, xc):
    return FpuCompareOperands(
        src_val_0=xc.get_float_reg(inst.get_src_reg_idx(0)),
        src_val_1=xc.get_float_reg(inst.get_src_reg_idx(1)),
    )


def _read_fpu_float_to_int(inst, xc):
    return FpuFloatToIntOperands(
        src_val_0=xc.get_float_reg(inst.get_src_reg_idx(0)),
        frm=xc.read_csr(0x002) & 0x7,
    )


def _read_fpu_int_to_float(inst, xc):
    return FpuIntToFloatOperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
        frm=xc.read_csr(0x002) & 0x7,
    )


def _read_fpu_fli(inst, xc):
    # FLI has no source registers (0 srcs, 1 float dst). The compute()
    # body is self-contained (indexes the fli immediate table via
    # self.machInst), so the operands dataclass is a placeholder only.
    return FpuFliOperands(
        imm=getattr(inst, "imm", 0),
    )


def _read_branch(inst, xc):
    src_val_1 = 0
    if inst.numSrcRegs > 1:
        src_val_1 = xc.get_int_reg(inst.get_src_reg_idx(1))
    return BranchOperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
        src_val_1=src_val_1,
        pc_val=xc.get_pc(),
        npc_val=xc.get_npc(),
        imm=inst.imm,
    )


def _read_jump_jal(inst, xc):
    return JumpJalOperands(
        pc_val=xc.get_pc(),
        npc_val=xc.get_npc(),
        imm=inst.imm,
    )


def _read_jump_jalr(inst, xc):
    from pyisa.riscv.riscv_isa import RiscvISA

    # Cm_jalt shares this category and has no source
    # register (numSrcRegs == 0): its src_val_0 is 0.
    src_val_0 = 0
    if inst.numSrcRegs > 0:
        src_val_0 = xc.get_int_reg(inst.get_src_reg_idx(0))
    return JumpJalrOperands(
        src_val_0=src_val_0,
        npc_val=xc.get_npc(),
        imm=inst.imm,
        jvt=xc.read_misc_reg(RiscvISA.MISCREG_JVT),
    )


def _read_jump_cj(inst, xc):
    from pyisa.riscv.riscv_isa import RiscvISA

    return JumpCJOperands(
        pc_val=xc.get_pc(),
        imm=inst.imm,
        jvt=xc.read_misc_reg(RiscvISA.MISCREG_JVT),
    )


def _read_jump_cjr(inst, xc):
    return JumpCJROperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
    )


def _read_csr(inst, xc):
    # CSR instructions read source reg + CSR value
    src_val = 0
    if inst.numSrcRegs > 0:
        src_val = xc.get_int_reg(inst.get_src_reg_idx(0))
    # Read CSR number from machInst
    from pyisa.riscv.runtime import bits

    csr_num = bits(inst.machInst, 31, 20)
    csr_val = xc.read_csr(csr_num)
    return CsrOperands(src_val_0=src_val, csr_val=csr_val, csr_num=csr_num)


def _read_system_priv(inst, xc):
    from pyisa.riscv.riscv_isa import RiscvISA

    priv_mode = xc.read_misc_reg(RiscvISA.MISCREG_PRV)
    mepc = xc.read_misc_reg(RiscvISA.MISCREG_MEPC)
    sepc = xc.read_misc_reg(RiscvISA.MISCREG_SEPC)
    mstatus = xc.read_misc_reg(RiscvISA.MISCREG_STATUS)
    return SystemPrivOperands(
        priv_mode=priv_mode,
        mepc=mepc,
        sepc=sepc,
        mstatus=mstatus,
    )


def _read_system_fence(inst, xc):
    from pyisa.riscv.runtime import bits

    succ = bits(inst.machInst, 23, 20)
    pred = bits(inst.machInst, 27, 24)
    fm = bits(inst.machInst, 31, 28)
    return SystemFenceOperands(succ=succ, pred=pred, fm=fm)


def _read_system_fence_i(inst, xc):
    return SystemFenceIOperands()


def _read_system_vsetvl(inst, xc):
    from pyisa.riscv.riscv_isa import RiscvISA
    from pyisa.riscv.runtime import bits

    vl_val = xc.read_misc_reg(RiscvISA.MISCREG_VL)
    vtype_val = xc.read_misc_reg(RiscvISA.MISCREG_VTYPE)
    # The generated classes declare numSrcRegs=0/srcRegSpecs=[]
    # (operands implicit), so get_src_reg_idx() has no spec to
    # index; the source registers are the machInst RS1/RS2 fields
    # (Vsetvl reads both, Vsetvli src_val_0 only, Vsetivli
    # neither -- its AVL is the uimm in its compute body).
    return SystemVsetvlOperands(
        src_val_0=xc.get_int_reg(bits(inst.machInst, 19, 15)),
        src_val_1=xc.get_int_reg(bits(inst.machInst, 24, 20)),
        vtype_val=vtype_val,
        csr_vl=vl_val,
    )


def _read_system_misc_stub(inst, xc):
    return SystemMiscStubOperands()


def _read_zcmp_stack(inst, xc):
    """Phase A: read SP for ZCMP stack ops."""
    sp_val = xc.get_int_reg(2)  # x2 = sp
    # Get stack op info from instruction metadata
    num_regs = getattr(inst, "num_regs", 0)
    stack_op = getattr(inst, "stack_op", 0)
    return LsuCmPushPopRetOperands(
        sp=sp_val,
        num_regs=num_regs,
        stack_op=stack_op,
    )


def _read_zcmp_mv(inst, xc):
    """Phase A: read source registers for ZCMP register move ops.

    V-5d: spec-driven, like every other reader - the
    pre-V-5d fill hardcoded a0/a1 for both classes, which
    was wrong for cm.mva01s (its sources are the RP-field
    registers). The classes declared no specs until the
    V-5d declaration, which is what the hardcoded fill was
    compensating for.
    """
    vals = []
    for i in range(inst.numSrcRegs):
        vals.append(xc.get_int_reg(inst.get_src_reg_idx(i)))
    while len(vals) < 2:
        vals.append(0)
    return IntAluCmMVSAOperands(
        src_val_0=vals[0],
        src_val_1=vals[1],
    )


def _read_pseudo_op(inst, xc):
    """Phase A: pseudo-ops (m5ops) have no operands."""
    return IntAluRROperands()


def _read_vec_alu_vv(inst, xc):
    """Phase A: read vector registers and CSRs for VV ALU ops."""
    vl_val = xc.get_vl()
    vtype_val = xc.get_vtype()
    from pyisa.riscv.phase_dataclasses import VecBits
    from pyisa.riscv.runtime import bits

    # vm is bit 25 of the machine word (the Instruction carries no
    # vm attribute; the dialect sources it from the word as well).
    vm = bits(inst.machInst, 25, 25)
    # v0 is the mask register: architectural register 0, never an
    # instruction source. Masked carry/merge bodies and the slide1
    # pair read it as operands.v0 — fill it unconditionally.
    v0_val = VecBits.from_bytes(xc.get_vec_reg(0))
    # Fill by SPEC POSITION, not by source order: VS1 -> vec_src_0,
    # VS2 -> vec_src_1, VS3 -> vec_src_2 (the MAC forms' old-vd
    # source), RS1 -> scalar_val/src_val_0 (the .vx forms
    # categorized VV). A bare source index is not a bound check:
    # arch reg 0 is a genuine source (vs1/vs2 = v0), so the only
    # bound is numSrcRegs itself.
    specs = getattr(inst, "srcRegSpecs", None) or []
    vec_src_0_val = VecBits()
    vec_src_1_val = VecBits()
    vec_src_2_val = VecBits()
    scalar_val = 0
    for i in range(inst.numSrcRegs):
        spec = specs[i] if i < len(specs) else ""
        idx = inst.get_src_reg_idx(i)
        if spec == "RS1":
            scalar_val = xc.get_int_reg(idx)
        elif spec == "VD":
            # The widening-MAC accumulator: vd read as a
            # source lands in the third slot (V-4b; pairs
            # with the isa_parser rule-8 correction - the
            # phased bodies read it from vec_src_2).
            vec_src_2_val = VecBits.from_bytes(xc.get_vec_reg(idx))
        elif spec == "VS2" or (not spec and i == 1):
            vec_src_1_val = VecBits.from_bytes(xc.get_vec_reg(idx))
        elif spec == "VS3" or (not spec and i == 2):
            vec_src_2_val = VecBits.from_bytes(xc.get_vec_reg(idx))
        else:
            vec_src_0_val = VecBits.from_bytes(xc.get_vec_reg(idx))
    # The old vd (V-5b): destRegSpecs[0] is the VD dest for
    # the VV classes; its current architectural value seeds
    # the phased result so undisturbed elements survive.
    dest_specs = getattr(inst, "destRegSpecs", None) or []
    vd_val = VecBits()
    if (
        inst.numDestRegs > 0
        and dest_specs
        and dest_specs[0] == "VD"
    ):
        vd_val = VecBits.from_bytes(
            xc.get_vec_reg(inst.get_dest_reg_idx(0))
        )
    return VecAluVVOperands(
        vec_src_0=vec_src_0_val,
        vec_src_1=vec_src_1_val,
        vl=vl_val,
        vtype=vtype_val,
        vm=vm,
        v0=v0_val,
        scalar_val=scalar_val,
        src_val_0=scalar_val,
        vec_src_2=vec_src_2_val,
        vd=vd_val,
    )


def _read_vec_alu_vx(inst, xc):
    """Phase A: read scalar + vector for VX ALU ops."""
    vl_val = xc.get_vl()
    vtype_val = xc.get_vtype()
    vm = getattr(inst, "vm", 1)
    scalar_val = (
        xc.get_int_reg(inst.get_src_reg_idx(0)) if inst.numSrcRegs > 0 else 0
    )
    vs2_idx = inst.get_src_reg_idx(1) if inst.numSrcRegs > 1 else 0
    from pyisa.riscv.phase_dataclasses import VecBits

    vec_src_val = (
        VecBits.from_bytes(xc.get_vec_reg(vs2_idx))
        if inst.numSrcRegs > 1
        else VecBits()
    )
    return VecAluVXOperands(
        scalar_val=scalar_val,
        vec_src=vec_src_val,
        vl=vl_val,
        vtype=vtype_val,
        vm=vm,
        v0=VecBits.from_bytes(xc.get_vec_reg(0)),
    )


def _read_vec_mask(inst, xc):
    """Phase A: read vector mask operands."""
    vl_val = xc.get_vl()
    vs1_idx = inst.get_src_reg_idx(0) if inst.numSrcRegs > 0 else 0
    vs2_idx = inst.get_src_reg_idx(1) if inst.numSrcRegs > 1 else 0
    from pyisa.riscv.phase_dataclasses import VecBits

    vec_src_0_val = (
        VecBits.from_bytes(xc.get_vec_reg(vs1_idx))
        if inst.numSrcRegs > 0
        else VecBits()
    )
    vec_src_1_val = (
        VecBits.from_bytes(xc.get_vec_reg(vs2_idx))
        if inst.numSrcRegs > 1
        else VecBits()
    )
    return VecMaskOperands(
        vec_src_0=vec_src_0_val,
        vec_src_1=vec_src_1_val,
        vl=vl_val,
        v0=VecBits.from_bytes(xc.get_vec_reg(0)),
    )


def _read_vec_whole_reg_move(inst, xc):
    """Phase A: read vector register for whole-register move."""
    vs_idx = inst.get_src_reg_idx(0) if inst.numSrcRegs > 0 else 0
    from pyisa.riscv.phase_dataclasses import VecBits

    vec_src_val = (
        VecBits.from_bytes(xc.get_vec_reg(vs_idx))
        if inst.numSrcRegs > 0
        else VecBits()
    )
    return VecWholeRegMoveOperands(vec_src=vec_src_val)


def _read_vec_scalar_move(inst, xc):
    """Phase A: read scalar value for vector scalar move."""
    vl_val = xc.get_vl()
    vtype_val = xc.get_vtype()
    scalar_val = (
        xc.get_int_reg(inst.get_src_reg_idx(0)) if inst.numSrcRegs > 0 else 0
    )
    return VecScalarMoveOperands(
        scalar_val=scalar_val,
        vl=vl_val,
        vtype=vtype_val,
    )


def _read_vec_extract(inst, xc):
    """Phase A: read vector register for extract to scalar.

    Completed at V-5c: the bodies read the source as
    vec_src_1 (the transform's vs2 mapping), the mask forms
    read v0, and vcpop/vfirst read vl - all filled here.
    """
    vtype_val = xc.get_vtype()
    vl_val = xc.get_vl()
    vs_idx = inst.get_src_reg_idx(0) if inst.numSrcRegs > 0 else 0
    from pyisa.riscv.phase_dataclasses import VecBits

    vec_src_val = (
        VecBits.from_bytes(xc.get_vec_reg(vs_idx))
        if inst.numSrcRegs > 0
        else VecBits()
    )
    return VecExtractToScalarOperands(
        vec_src_1=vec_src_val,
        v0=VecBits.from_bytes(xc.get_vec_reg(0)),
        vl=vl_val,
        vtype=vtype_val,
    )


def _read_vec_lsu_load(inst, xc):
    """Phase A: read operands for a vector load (V-3a completion).

    Fills by spec position, the _read_vec_alu_vv pattern: RS1 ->
    base/src_val_0/scalar_val, RS2 -> src_val_1 (the strided
    forms' stride register), VS2 -> vec_src_1 (the indexed
    forms' index vector). v0 is architectural register 0,
    filled unconditionally (no categorized body reads it; the
    dataclass carries it for completeness). vtype rides for
    the indexed forms' sew derivation."""
    from pyisa.riscv.phase_dataclasses import VecBits

    vl_val = xc.get_vl()
    vtype_val = xc.get_vtype()
    specs = getattr(inst, "srcRegSpecs", None) or []
    base_val = 0
    src_val_1 = 0
    vec_src_1_val = VecBits()
    for i in range(inst.numSrcRegs):
        spec = specs[i] if i < len(specs) else ""
        idx = inst.get_src_reg_idx(i)
        if spec == "RS2":
            src_val_1 = xc.get_int_reg(idx)
        elif spec == "VS2":
            vec_src_1_val = VecBits.from_bytes(xc.get_vec_reg(idx))
        else:
            base_val = xc.get_int_reg(idx)
    return VecLsuUnitStrideLoadOperands(
        base=base_val,
        vl=vl_val,
        v0=VecBits.from_bytes(xc.get_vec_reg(0)),
        src_val_0=base_val,
        src_val_1=src_val_1,
        scalar_val=base_val,
        vtype=vtype_val,
        vec_src_1=vec_src_1_val,
    )


def _read_vec_lsu_store(inst, xc):
    """Phase A: read operands for a vector store (V-3a
    completion; V-5e strided/indexed completion).

    Fills by spec position, mirroring _read_vec_lsu_load:
    RS1 -> base/src_val_0/scalar_val, RS2 -> src_val_1
    (the strided forms' stride register), VS2 ->
    vec_src_1 (the indexed forms' index vector), VS3 ->
    the store data, carried in BOTH vec_src (the field
    this reader historically filled) and vec_src_0 (the
    field the compute bodies read). v0 filled
    unconditionally, as in the load reader; vtype rides
    for the indexed forms' sew derivation."""
    from pyisa.riscv.phase_dataclasses import VecBits

    vl_val = xc.get_vl()
    vtype_val = xc.get_vtype()
    specs = getattr(inst, "srcRegSpecs", None) or []
    base_val = 0
    src_val_1 = 0
    vec_src_val = VecBits()
    vec_src_1_val = VecBits()
    for i in range(inst.numSrcRegs):
        spec = specs[i] if i < len(specs) else ""
        idx = inst.get_src_reg_idx(i)
        if spec == "VS3":
            vec_src_val = VecBits.from_bytes(xc.get_vec_reg(idx))
        elif spec == "VS2":
            vec_src_1_val = VecBits.from_bytes(
                xc.get_vec_reg(idx))
        elif spec == "RS2":
            src_val_1 = xc.get_int_reg(idx)
        else:
            base_val = xc.get_int_reg(idx)
    return VecLsuUnitStrideStoreOperands(
        base=base_val,
        vec_src=vec_src_val,
        vl=vl_val,
        v0=VecBits.from_bytes(xc.get_vec_reg(0)),
        src_val_0=base_val,
        src_val_1=src_val_1,
        scalar_val=base_val,
        vtype=vtype_val,
        vec_src_0=vec_src_val,
        vec_src_1=vec_src_1_val,
    )


def _read_vec_lsu_stub(inst, xc):
    """Phase A: vector LSU stubs have no operands (for now)."""
    return VecLsuStubOperands()


# ============================================================
# Phase B2: Memory Access (LSU only)
# ============================================================


def _mem_access_int_load(xc, compute_result, inst):
    """Phase B2: perform memory read using EA from compute."""
    mem_size = getattr(inst, "mem_size", 8)
    mem_data = xc.mem_read(compute_result.eff_addr, mem_size)
    return LsuIntLoadResult(result_0=mem_data)


def _mem_access_int_store(xc, compute_result, inst):
    """Phase B2: perform memory write using EA and store_data from compute."""
    mem_size = getattr(inst, "mem_size", 8)
    xc.mem_write(compute_result.eff_addr, mem_size, compute_result.store_data)
    return LsuIntStoreResult()


def _mem_access_float_load(xc, compute_result, inst):
    """Phase B2: perform float memory read using EA from compute."""
    mem_size = getattr(inst, "mem_size", 8)
    mem_data = xc.mem_read(compute_result.eff_addr, mem_size)
    return LsuFloatLoadResult(result_0=mem_data)


def _mem_access_float_store(xc, compute_result, inst):
    """Phase B2: perform float memory write using EA and store_data from compute."""
    mem_size = getattr(inst, "mem_size", 8)
    xc.mem_write(compute_result.eff_addr, mem_size, compute_result.store_data)
    return LsuFloatStoreResult()


def _mem_access_atomic(xc, compute_result, inst):
    """Phase B2: perform atomic RMW using EA from compute."""
    EA = compute_result.eff_addr
    mnemonic = inst.mnemonic.lower() if hasattr(inst, "mnemonic") else ""
    size = 4 if "_w" in mnemonic else 8
    # Determine AMO operation from mnemonic
    if "swap" in mnemonic:
        op = "swap"
    elif "add" in mnemonic:
        op = "add"
    elif "xor" in mnemonic:
        op = "xor"
    elif "or" in mnemonic:
        op = "or"
    elif "and" in mnemonic:
        op = "and"
    elif "minu" in mnemonic:
        op = "minu"
    elif "min" in mnemonic and "minu" not in mnemonic:
        op = "min"
    elif "maxu" in mnemonic:
        op = "maxu"
    elif "max" in mnemonic and "maxu" not in mnemonic:
        op = "max"
    else:
        op = "add"
    rs2 = xc.get_int_reg(inst.get_src_reg_idx(1))
    old_val = xc.atomic_rmw(EA, size, rs2, op)
    return LsuAtomicResult(result_0=old_val)


def _mem_access_lr_sc(xc, compute_result, inst):
    """Phase B2: perform LR/SC using EA from compute."""
    EA = compute_result.eff_addr
    mnemonic = inst.mnemonic.lower() if hasattr(inst, "mnemonic") else ""
    if "lr" in mnemonic:
        size = 4 if "_w" in mnemonic else 8
        val = xc.load_reserved(EA, size)
        return LsuLrScResult(result_0=val)
    else:  # sc
        size = 4 if "_w" in mnemonic else 8
        rs2 = xc.get_int_reg(inst.get_src_reg_idx(1))
        success = xc.store_conditional(EA, size, rs2)
        return LsuLrScResult(result_0=0 if success else 1)


# ============================================================
# Phase C: Write Results
# ============================================================


def _write_int_1d(inst, xc, result):
    """Write 1 int dest register."""
    xc.set_int_reg(inst.get_dest_reg_idx(0), result.result_0)


def _write_int_2d(inst, xc, result):
    """Write 2 int dest registers."""
    xc.set_int_reg(inst.get_dest_reg_idx(0), result.result_0)
    xc.set_int_reg(inst.get_dest_reg_idx(1), result.result_1)


def _write_float_1d(inst, xc, result):
    """Write 1 float dest register."""
    xc.set_float_reg(inst.get_dest_reg_idx(0), result.result_0)


def _write_int_1d_npc(inst, xc, result):
    """Write 1 int dest register + set NPC."""
    xc.set_int_reg(inst.get_dest_reg_idx(0), result.result_0)
    xc.set_npc(result.new_npc)


def _write_npc(xc, result):
    """Set NPC only (branches)."""
    xc.set_npc(result.new_npc)


def _write_csr(inst, xc, result):
    """Write CSR + 1 int dest register."""
    xc.set_int_reg(inst.get_dest_reg_idx(0), result.result_0)
    if result.new_csr_val != 0 or result.csr_num != 0:
        xc.write_csr(result.csr_num, result.new_csr_val)


def _write_system_priv(inst, xc, result):
    """Write NPC for system instructions, or execute trap in functional model."""
    if result.trap_detect:
        # In the functional execute_phased() model, execute the trap here
        # (In O3 pipeline, trap_detect is forwarded to Commit for execution)
        if result.trap_type == 1:  # TrapType.ECALL
            xc.do_ecall()
        elif result.trap_type == 2:  # TrapType.EBREAK
            xc.do_ebreak()
        elif result.trap_type == 3:  # TrapType.MRET
            new_pc = xc.do_mret()
            xc.set_npc(new_pc)
        elif result.trap_type == 4:  # TrapType.SRET
            new_pc = xc.do_sret()
            xc.set_npc(new_pc)
        elif result.trap_type == 5:  # TrapType.WFI
            xc.do_wfi()
        elif result.trap_type == 7:  # TrapType.MNRET
            pass  # Simplified
    elif result.new_npc != 0:
        xc.set_npc(result.new_npc)


def _write_system_fence(inst, xc, result):
    """Execute fence."""
    inst.execute(xc)


def _write_system_fence_i(inst, xc, result):
    """Execute fence.i."""
    inst.execute(xc)


def _write_system_vsetvl(inst, xc, result):
    """Write vsetvl result including vl and vtype CSRs."""
    from pyisa.riscv.runtime import bits

    # destRegSpecs is empty for this family (see the reader);
    # the dest register is the machInst RD field.
    xc.set_int_reg(bits(inst.machInst, 11, 7), result.result_0)
    xc.setMiscReg(0xC21, result.new_vtype)  # MISCREG_VTYPE
    xc.setMiscReg(0xC20, result.new_vl)  # MISCREG_VL


def _write_system_misc_stub(inst, xc, result):
    """Execute misc system stub."""
    inst.execute(xc)


def _write_zcmp_stack(inst, xc, result):
    """Write back ZCMP stack push/pop results."""
    # Write SP
    if inst.numDestRegs > 0:
        xc.set_int_reg(inst.get_dest_reg_idx(0), result.result_0)
    # Write back additional popped registers
    for i, reg_idx in enumerate(result.reg_list):
        if i < len(result.reg_values):
            xc.set_int_reg(reg_idx, result.reg_values[i])
    # Set NPC for popret/popretz
    if result.new_npc != 0:
        xc.set_npc(result.new_npc)


def _write_zcmp_mv(inst, xc, result):
    """Write back ZCMP register move results."""
    if inst.numDestRegs > 0:
        xc.set_int_reg(inst.get_dest_reg_idx(0), result.result_0)
    if inst.numDestRegs > 1:
        xc.set_int_reg(inst.get_dest_reg_idx(1), result.result_1)


def _write_pseudo_op(inst, xc, result):
    """Pseudo-ops are no-ops."""
    pass


def _write_vec_alu_vv(inst, xc, result):
    """Write back vector ALU result."""
    if inst.numDestRegs > 0:
        import math

        from pyisa.riscv.phase_dataclasses import VecBits

        vb = result.vec_result
        byte_len = max(vb._vlen // 8, 16)
        xc.set_vec_reg(
            inst.get_dest_reg_idx(0), vb.value.to_bytes(byte_len, "little")
        )


def _write_vec_alu_vx(inst, xc, result):
    """Write back vector ALU VX result."""
    if inst.numDestRegs > 0:
        import math

        from pyisa.riscv.phase_dataclasses import VecBits

        vb = result.vec_result
        byte_len = max(vb._vlen // 8, 16)
        xc.set_vec_reg(
            inst.get_dest_reg_idx(0), vb.value.to_bytes(byte_len, "little")
        )


def _write_vec_mask(inst, xc, result):
    """Write back vector mask result."""
    if result.vec_result and inst.numDestRegs > 0:
        import math

        from pyisa.riscv.phase_dataclasses import VecBits

        vb = result.vec_result
        byte_len = max(vb._vlen // 8, 16)
        xc.set_vec_reg(
            inst.get_dest_reg_idx(0), vb.value.to_bytes(byte_len, "little")
        )
    if result.int_result != 0 and inst.numDestRegs > 1:
        xc.set_int_reg(inst.get_dest_reg_idx(1), result.int_result)


def _write_vec_whole_reg_move(inst, xc, result):
    """Write back whole-register vector move."""
    if inst.numDestRegs > 0 and result.vec_result:
        import math

        from pyisa.riscv.phase_dataclasses import VecBits

        vb = result.vec_result
        byte_len = max(vb._vlen // 8, 16)
        xc.set_vec_reg(
            inst.get_dest_reg_idx(0), vb.value.to_bytes(byte_len, "little")
        )


def _write_vec_scalar_move(inst, xc, result):
    """Write back vector scalar move result."""
    if inst.numDestRegs > 0 and result.vec_result:
        import math

        from pyisa.riscv.phase_dataclasses import VecBits

        vb = result.vec_result
        byte_len = max(vb._vlen // 8, 16)
        xc.set_vec_reg(
            inst.get_dest_reg_idx(0), vb.value.to_bytes(byte_len, "little")
        )


def _write_vec_extract(inst, xc, result):
    """Write back vector extract to scalar.

    V-5c: vfmv.f.s's dest is an FD spec - write the float
    file for it; the int extracts keep set_int_reg.
    """
    if inst.numDestRegs > 0:
        if inst.destRegSpecs and inst.destRegSpecs[0] == "FD":
            xc.set_float_reg(
                inst.get_dest_reg_idx(0), result.result_0)
        else:
            xc.set_int_reg(
                inst.get_dest_reg_idx(0), result.result_0)


def _write_vec_lsu_load(inst, xc, result):
    """Write back vector load result."""
    if inst.numDestRegs > 0 and result.vec_result:
        import math

        from pyisa.riscv.phase_dataclasses import VecBits

        vb = result.vec_result
        byte_len = max(vb._vlen // 8, 16)
        xc.set_vec_reg(
            inst.get_dest_reg_idx(0), vb.value.to_bytes(byte_len, "little")
        )


def _write_vec_lsu_store(inst, xc, result):
    """Vector stores have no register writeback."""
    pass


def _write_vec_lsu_stub(inst, xc, result):
    """Vector LSU stubs have no register writeback."""
    pass


def _write_lsu_int_load(inst, xc, result):
    """Write loaded value to int dest register."""
    xc.set_int_reg(inst.get_dest_reg_idx(0), result.result_0)


def _write_lsu_float_load(inst, xc, result):
    """Write loaded value to float dest register."""
    xc.set_float_reg(inst.get_dest_reg_idx(0), result.result_0)


def _write_lsu_int_store(inst, xc, result):
    """No register writeback for int stores."""
    pass


def _write_lsu_float_store(inst, xc, result):
    """No register writeback for float stores."""
    pass


def _write_lsu_atomic(inst, xc, result):
    """Write atomic result to int dest register."""
    if inst.numDestRegs > 0:
        xc.set_int_reg(inst.get_dest_reg_idx(0), result.result_0)


def _write_lsu_lr_sc(inst, xc, result):
    """Write LR/SC result to int dest register."""
    if inst.numDestRegs > 0:
        xc.set_int_reg(inst.get_dest_reg_idx(0), result.result_0)


def _write_branch(inst, xc, result):
    """Set NPC for branch."""
    xc.set_npc(result.new_npc)


def _write_jump_jal(inst, xc, result):
    """Write link register + set NPC."""
    xc.set_int_reg(inst.get_dest_reg_idx(0), result.result_0)
    xc.set_npc(result.new_npc)


def _write_jump_jalr(inst, xc, result):
    """Write link register + set NPC."""
    xc.set_int_reg(inst.get_dest_reg_idx(0), result.result_0)
    xc.set_npc(result.new_npc)


def _write_jump_cj(inst, xc, result):
    """Set NPC only (compressed jump, no link register)."""
    xc.set_npc(result.new_npc)


def _write_jump_cjr(inst, xc, result):
    """Set NPC only (compressed jump register, no link register)."""
    xc.set_npc(result.new_npc)


# ============================================================
# Dispatch Tables
# ============================================================

_PHASE_A_DISPATCH = {
    "INT_ALU_RR": _read_int_alu_rr,
    "INT_ALU_CM_MV": _read_int_alu_rr,  # C_MV: 1 src, uses same reader with guard
    "INT_ALU_RI": _read_int_alu_ri,
    "LUI_AUIPC": _read_lui_auipc,
    "LSU_INT_LOAD": _read_lsu_int_load,
    "LSU_INT_STORE": _read_lsu_int_store,
    "LSU_FLOAT_LOAD": _read_lsu_float_load,
    "LSU_FLOAT_STORE": _read_lsu_float_store,
    "LSU_ATOMIC": _read_lsu_atomic,
    "LSU_LR_SC": _read_lsu_lr_sc,
    "FPU_RR": _read_fpu_rr,
    "FPU_RI": _read_fpu_ri,
    "FPU_FMA": _read_fpu_fma,
    "FPU_COMPARE": _read_fpu_compare,
    "FPU_FLOAT_TO_INT": _read_fpu_float_to_int,
    "FPU_INT_TO_FLOAT": _read_fpu_int_to_float,
    "FPU_FLI": _read_fpu_fli,
    "BRANCH": _read_branch,
    "JUMP_JAL": _read_jump_jal,
    "JUMP_JALR": _read_jump_jalr,
    "JUMP_CJ": _read_jump_cj,
    "JUMP_CJR": _read_jump_cjr,
    "CSR": _read_csr,
    "SYSTEM_PRIV": _read_system_priv,
    "SYSTEM_FENCE": _read_system_fence,
    "SYSTEM_FENCE_I": _read_system_fence_i,
    "SYSTEM_VSETVL": _read_system_vsetvl,
    "SYSTEM_MISC_STUB": _read_system_misc_stub,
    "ZCMP_STACK": _read_zcmp_stack,
    "ZCMP_MV": _read_zcmp_mv,
    "PSEUDO_OP": _read_pseudo_op,
    "VEC_ALU_VV": _read_vec_alu_vv,
    "VEC_ALU_VX": _read_vec_alu_vx,
    "VEC_MASK": _read_vec_mask,
    "VEC_WHOLE_REG_MOVE": _read_vec_whole_reg_move,
    "VEC_SCALAR_MOVE": _read_vec_scalar_move,
    "VEC_EXTRACT_TO_SCALAR": _read_vec_extract,
    "VEC_LSU_UNIT_STRIDE_LOAD": _read_vec_lsu_load,
    "VEC_LSU_UNIT_STRIDE_STORE": _read_vec_lsu_store,
    "VEC_LSU_STUB": _read_vec_lsu_stub,
}

_PHASE_B2_DISPATCH = {
    "LSU_INT_LOAD": _mem_access_int_load,
    "LSU_INT_STORE": _mem_access_int_store,
    "LSU_FLOAT_LOAD": _mem_access_float_load,
    "LSU_FLOAT_STORE": _mem_access_float_store,
    "LSU_ATOMIC": _mem_access_atomic,
    "LSU_LR_SC": _mem_access_lr_sc,
}

_PHASE_C_DISPATCH = {
    "INT_ALU_RR": _write_int_1d,
    "INT_ALU_CM_MV": _write_int_1d,  # C_MV: same write as INT_ALU_RR
    "INT_ALU_RI": _write_int_1d,
    "LUI_AUIPC": _write_int_1d,
    "LSU_INT_LOAD": _write_lsu_int_load,
    "LSU_INT_STORE": _write_lsu_int_store,
    "LSU_FLOAT_LOAD": _write_lsu_float_load,
    "LSU_FLOAT_STORE": _write_lsu_float_store,
    "LSU_ATOMIC": _write_lsu_atomic,
    "LSU_LR_SC": _write_lsu_lr_sc,
    "FPU_RR": _write_float_1d,
    "FPU_RI": _write_float_1d,
    "FPU_FMA": _write_float_1d,
    "FPU_COMPARE": _write_int_1d,
    "FPU_FLOAT_TO_INT": _write_int_1d,
    "FPU_INT_TO_FLOAT": _write_float_1d,
    "FPU_FLI": _write_float_1d,
    "BRANCH": _write_branch,
    "JUMP_JAL": _write_jump_jal,
    "JUMP_JALR": _write_jump_jalr,
    "JUMP_CJ": _write_jump_cj,
    "JUMP_CJR": _write_jump_cjr,
    "CSR": _write_csr,
    "SYSTEM_PRIV": _write_system_priv,
    "SYSTEM_FENCE": _write_system_fence,
    "SYSTEM_FENCE_I": _write_system_fence_i,
    "SYSTEM_VSETVL": _write_system_vsetvl,
    "SYSTEM_MISC_STUB": _write_system_misc_stub,
    "ZCMP_STACK": _write_zcmp_stack,
    "ZCMP_MV": _write_zcmp_mv,
    "PSEUDO_OP": _write_pseudo_op,
    "VEC_ALU_VV": _write_vec_alu_vv,
    "VEC_ALU_VX": _write_vec_alu_vx,
    "VEC_MASK": _write_vec_mask,
    "VEC_WHOLE_REG_MOVE": _write_vec_whole_reg_move,
    "VEC_SCALAR_MOVE": _write_vec_scalar_move,
    "VEC_EXTRACT_TO_SCALAR": _write_vec_extract,
    "VEC_LSU_UNIT_STRIDE_LOAD": _write_vec_lsu_load,
    "VEC_LSU_UNIT_STRIDE_STORE": _write_vec_lsu_store,
    "VEC_LSU_STUB": _write_vec_lsu_stub,
}


# ============================================================
# Main Entry Point
# ============================================================

# Categories where compute() is pure and the true phased dispatch works.
# Other categories fall back to monolithic execute().
# Start conservative — only categories verified to work correctly.
_PHASED_COMPATIBLE_CATEGORIES = {
    "INT_ALU_RR",
    "INT_ALU_RI",
    "INT_ALU_CM_MV",
    "LUI_AUIPC",
    "BRANCH",
    "JUMP_JAL",
    "JUMP_JALR",
    "JUMP_CJ",
    "JUMP_CJR",
    "FPU_RR",
    "FPU_RI",
    "FPU_FMA",
    "FPU_COMPARE",
    "FPU_FLOAT_TO_INT",
    "FPU_INT_TO_FLOAT",
    "FPU_FLI",
    "LSU_INT_LOAD",
    "LSU_INT_STORE",
    "LSU_FLOAT_LOAD",
    "LSU_FLOAT_STORE",
    "LSU_ATOMIC",
    "LSU_LR_SC",
    "CSR",
    "SYSTEM_PRIV",
    "SYSTEM_FENCE",
    "SYSTEM_FENCE_I",
    "SYSTEM_VSETVL",
    "PSEUDO_OP",
    "ZCMP_STACK",
    "ZCMP_MV",
    "VEC_ALU_VV",
    "VEC_ALU_VX",
    "VEC_MASK",
    "VEC_WHOLE_REG_MOVE",
    "VEC_SCALAR_MOVE",
    "VEC_EXTRACT_TO_SCALAR",
    "VEC_LSU_UNIT_STRIDE_LOAD",
    "VEC_LSU_UNIT_STRIDE_STORE",
    "VEC_LSU_STUB",
}


# ============================================================
# Result Extractor Dispatch (for FUPool/fu_complete integration)
# ============================================================


def _extract_int_alu_rr(result):
    """Extract INT_ALU_RR result."""
    return ExtractedResult(
        dest_vals=[result.result_0],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_int_alu_ri(result):
    """Extract INT_ALU_RI result."""
    return ExtractedResult(
        dest_vals=[result.result_0],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_lui_auipc(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_int_alu_cm_mv(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_lsu_load(result):
    return ExtractedResult(
        eff_addr=getattr(result, "eff_addr", 0),
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_lsu_store(result):
    return ExtractedResult(
        eff_addr=getattr(result, "eff_addr", 0),
        store_data=getattr(result, "store_data", 0),
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_lsu_atomic(result):
    # rv64ua: the FUPool Phase-B result is LsuEaResult (eff_addr only — the
    # RMW old value is produced by the LSQ at LQ completion). The result_0
    # dest is only present on the Phase-B2/C result (LsuAtomicResult); guard
    # with getattr so the Phase-B extractor does not crash.
    return ExtractedResult(
        dest_vals=[getattr(result, "result_0", 0)],
        eff_addr=getattr(result, "eff_addr", 0),
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_lsu_lr_sc(result):
    # rv64ua: same LsuEaResult-vs-result_0 guard as _extract_lsu_atomic.
    return ExtractedResult(
        dest_vals=[getattr(result, "result_0", 0)],
        eff_addr=getattr(result, "eff_addr", 0),
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_fpu_rr(result):
    # D3: forward IEEE-754 exception flags (NV/DZ/OF/UF/NX) from the Fpu*
    # Result dataclass to ExtractedResult so FUPool can stamp the completion
    # bundle and WriteBack can OR-accrue into fcsr.fflags.
    return ExtractedResult(
        dest_vals=[result.result_0],
        flags=getattr(result, "flags", 0),
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_fpu_ri(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        flags=getattr(result, "flags", 0),
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_fpu_fma(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        flags=getattr(result, "flags", 0),
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_fpu_compare(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        flags=getattr(result, "flags", 0),
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_fpu_float_to_int(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        flags=getattr(result, "flags", 0),
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_fpu_int_to_float(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        flags=getattr(result, "flags", 0),
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_fpu_fli(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        flags=getattr(result, "flags", 0),
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_branch(result):
    return ExtractedResult(
        branch_taken=result.branch_taken,
        actual_target=result.new_npc,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_jump_jal(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        actual_target=result.new_npc,
        branch_taken=True,  # JAL is unconditional - always taken
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_jump_jalr(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        actual_target=result.new_npc,
        branch_taken=True,  # JALR is unconditional - always taken
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_jump_cj(result):
    return ExtractedResult(
        actual_target=result.new_npc,
        branch_taken=True,  # C_J is unconditional - always taken
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_jump_cjr(result):
    return ExtractedResult(
        actual_target=result.new_npc,
        branch_taken=True,  # C_JR is unconditional - always taken
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_csr(result):
    # new_csr_val is the value to write to the CSR (rs1 for CSRRW, computed
    # for CSRRS/CSRRC). result_0 is the OLD CSR value for rd. WriteBack must
    # fire wb_csr_write(csr_num, new_csr_val), NOT use result_data[0] (which
    # is the old CSR value for the rd register write).
    #
    # CSR legality (unimplemented CSRs like mnstatus 0x744 / Smrnmi,
    # privilege violations) is checked in the FUPool dispatch via
    # RiscvISA.validate_csr_access_for_prv — see fu_pool_cl.py §3.2 and
    # FUPool_Block_Spec.md §2.4. The fault flags are set on the CsrResult
    # before this extractor runs; we just propagate them.
    return ExtractedResult(
        dest_vals=[result.result_0],
        new_csr_val=result.new_csr_val,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_system_priv(result):
    """Extract SYSTEM_PRIV result.

    Two categories of SYSTEM_PRIV instructions:
    1. Real traps (ECALL/EBREAK/WFI): fault_detect=True, redirect to mtvec
       via Commit's trap path.
    2. Return-from-trap (MRET/SRET/MNRET): compute() sets new_npc=mepc/sepc
       (pre-read by ReadOperandBaseCL) and trap_detect=True (deprecated but
       signals return-from-trap). Propagate fault_detect=True with
       fault_type=0 so Commit's trap path calls cpu_trap for privilege
       switching (PRV = MPP, mstatus update). actual_target=new_npc so
       Commit's trap handler redirects the frontend to mepc/sepc.
    A return-from-trap is a TRAP ONLY (plan-set NEW PROBLEM 7, GRILL
    DECISION 5 Option A): no branch_taken — the frontend redirect happens at
    commit-time trap squash, like ECALL. Setting branch_taken=True here caused
    an IEW mispredict redirect AND a Commit trap on the same instruction →
    two same-SQ squash walks → ROB squash_seq double-free (FreeList
    DOUBLE-FREE DETECTED). Matches gem5 + pyisa ADR 0002 (MRET = unconditional
    trap via fault_detect only).
    Operand-dependent faults (illegal SRET from U-mode) are also forwarded.
    """
    # Return-from-trap: new_npc set by compute(), no operand-dependent fault.
    # fault_detect=True so Commit calls cpu_trap (privilege switch).
    # fault_type=0 signals "return-from-trap" to Commit (redirect to mepc,
    # not mtvec). NO branch_taken — trap-only (frontend redirect at commit).
    if (not result.fault_detect) and result.new_npc != 0:
        return ExtractedResult(
            actual_target=result.new_npc,
            fault_detect=True,
            fault_type=0,
        )
    # Real trap or fault: propagate via fault_detect
    return ExtractedResult(
        actual_target=result.new_npc,
        fault_detect=result.fault_detect or result.trap_detect,
        fault_type=(
            result.fault_type
            if result.fault_detect
            else result.trap_cause if result.trap_detect else 0
        ),
    )


def _extract_system_fence(result):
    return ExtractedResult(
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_pseudo_op(result):
    return ExtractedResult()


def _extract_zcmp_stack(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        actual_target=result.new_npc,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_zcmp_mv(result):
    return ExtractedResult(
        dest_vals=[result.result_0, result.result_1],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_system_vsetvl(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


# ---------------------------------------------------------------------------
# VEC_* extractors (pyisa ADR 0003 — added 2026-07-05)
#
# Single VecBits per dest (no LMUL>1) — see CONTEXT.md "Single VecBits per
# dest" and VECTOR_LMUL_UOP_SPLITTING_REQUIREMENTS.md for the deferred LMUL>1
# support plan. Each vector instruction produces one VLEN-wide VecBits written
# to a single physical vector register (dest_vals[0] = vec_result.value).
# ---------------------------------------------------------------------------


def _extract_vec_alu_vv(result):
    """Extract VEC_ALU_VV result: vec_result → dest_vals[0]."""
    return ExtractedResult(
        dest_vals=[result.vec_result.value],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_alu_vx(result):
    """Extract VEC_ALU_VX result: vec_result → dest_vals[0]."""
    return ExtractedResult(
        dest_vals=[result.vec_result.value],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_mask(result):
    """Extract VEC_MASK result: vec_result → dest_vals[0].

    VecMaskResult also carries int_result (scalar mask reduction result),
    but the primary dest is the vector mask register (vec_result).
    """
    return ExtractedResult(
        dest_vals=[result.vec_result.value],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_whole_reg_move(result):
    """Extract VEC_WHOLE_REG_MOVE result: vec_result → dest_vals[0]."""
    return ExtractedResult(
        dest_vals=[result.vec_result.value],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_scalar_move(result):
    """Extract VEC_SCALAR_MOVE result: vec_result → dest_vals[0]."""
    return ExtractedResult(
        dest_vals=[result.vec_result.value],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_extract_to_scalar(result):
    """Extract VEC_EXTRACT_TO_SCALAR result: result_0 → dest_vals[0].

    This category writes to an integer register (result_0), not a vector
    register.
    """
    return ExtractedResult(
        dest_vals=[result.result_0],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_lsu_unit_stride_load(result):
    """Extract VEC_LSU_UNIT_STRIDE_LOAD result.

    Vector loads produce a list of eff_addrs (one per element). The primary
    eff_addr for the LSQ is the first element's address (base + 0). The full
    eff_addrs list is carried on the Result dataclass (the LSQ reads it via
    the Instruction object reference for multi-element memory access).
    """
    eff_addr = result.eff_addrs[0] if result.eff_addrs else 0
    return ExtractedResult(
        eff_addr=eff_addr,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_lsu_unit_stride_store(result):
    """Extract VEC_LSU_UNIT_STRIDE_STORE result.

    Vector stores produce eff_addrs + store_data lists. The primary eff_addr
    is the first element's address; store_data[0] is the first element's
    store data. The full lists are carried on the Result dataclass for the
    LSQ's multi-element memory access.
    """
    eff_addr = result.eff_addrs[0] if result.eff_addrs else 0
    store_data = result.store_data[0] if result.store_data else 0
    return ExtractedResult(
        eff_addr=eff_addr,
        store_data=store_data,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_lsu_stub(result):
    """Extract VEC_LSU_STUB result: no dest data, just fault flags."""
    return ExtractedResult(
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


_RESULT_EXTRACTOR_DISPATCH = {
    "INT_ALU_RR": _extract_int_alu_rr,
    "INT_ALU_RI": _extract_int_alu_ri,
    "INT_ALU_CM_MV": _extract_int_alu_cm_mv,
    "LUI_AUIPC": _extract_lui_auipc,
    "LSU_INT_LOAD": _extract_lsu_load,
    "LSU_INT_STORE": _extract_lsu_store,
    "LSU_FLOAT_LOAD": _extract_lsu_load,
    "LSU_FLOAT_STORE": _extract_lsu_store,
    "LSU_ATOMIC": _extract_lsu_atomic,
    "LSU_LR_SC": _extract_lsu_lr_sc,
    "FPU_RR": _extract_fpu_rr,
    "FPU_RI": _extract_fpu_ri,
    "FPU_FMA": _extract_fpu_fma,
    "FPU_COMPARE": _extract_fpu_compare,
    "FPU_FLOAT_TO_INT": _extract_fpu_float_to_int,
    "FPU_INT_TO_FLOAT": _extract_fpu_int_to_float,
    "FPU_FLI": _extract_fpu_fli,
    "BRANCH": _extract_branch,
    "JUMP_JAL": _extract_jump_jal,
    "JUMP_JALR": _extract_jump_jalr,
    "JUMP_CJ": _extract_jump_cj,
    "JUMP_CJR": _extract_jump_cjr,
    "CSR": _extract_csr,
    "SYSTEM_PRIV": _extract_system_priv,
    "SYSTEM_FENCE": _extract_system_fence,
    "SYSTEM_FENCE_I": _extract_system_fence,
    "SYSTEM_VSETVL": _extract_system_vsetvl,
    "PSEUDO_OP": _extract_pseudo_op,
    "ZCMP_STACK": _extract_zcmp_stack,
    "ZCMP_MV": _extract_zcmp_mv,
    # VEC_* extractors (added 2026-07-05, pyisa ADR 0003)
    "VEC_ALU_VV": _extract_vec_alu_vv,
    "VEC_ALU_VX": _extract_vec_alu_vx,
    "VEC_MASK": _extract_vec_mask,
    "VEC_WHOLE_REG_MOVE": _extract_vec_whole_reg_move,
    "VEC_SCALAR_MOVE": _extract_vec_scalar_move,
    "VEC_EXTRACT_TO_SCALAR": _extract_vec_extract_to_scalar,
    "VEC_LSU_UNIT_STRIDE_LOAD": _extract_vec_lsu_unit_stride_load,
    "VEC_LSU_UNIT_STRIDE_STORE": _extract_vec_lsu_unit_stride_store,
    "VEC_LSU_STUB": _extract_vec_lsu_stub,
}


def extract_results(category, result):
    """Extract fu_complete fields from a category-typed result dataclass.

    Args:
        category: Category string (e.g., 'INT_ALU_RR')
        result: Category-typed result dataclass

    Returns:
        ExtractedResult with populated fields
    """
    extractor = _RESULT_EXTRACTOR_DISPATCH.get(category)
    if extractor is None:
        return ExtractedResult()
    return extractor(result)


def execute_phased(inst, xc, trace_data=None):
    """Execute an instruction using three-phase decomposition.

    Phase A: Read operands from xc → CategoryOperands
    Phase B: inst.compute(operands) → CategoryResult
    Phase B2 (LSU only): Memory access → CategoryResult
    Phase C: Write results to xc

    Falls back to inst.execute(xc) for categories where compute()
    is not yet pure (CSR, system, LSU, vector, etc.).
    """
    cat = getattr(inst, "category", None)

    if cat is None or cat not in _PHASED_COMPATIBLE_CATEGORIES:
        # Fallback to monolithic execute for incompatible categories
        execute_phased._fallback_count += 1
        execute_phased._fallback_cats[cat] = (
            execute_phased._fallback_cats.get(cat, 0) + 1
        )
        inst.execute(xc, trace_data)
        return None

    try:
        # Phase A: Read operands
        operands = _PHASE_A_DISPATCH[cat](inst, xc)

        # Phase B: Compute
        compute_result = inst.compute(operands)

        # Phase B2: Memory access (LSU only)
        if cat in _PHASE_B2_DISPATCH:
            result = _PHASE_B2_DISPATCH[cat](xc, compute_result, inst)
        else:
            result = compute_result

        # Phase C: Write results
        _PHASE_C_DISPATCH[cat](inst, xc, result)
        execute_phased._phased_count += 1
        execute_phased._phased_cats[cat] = (
            execute_phased._phased_cats.get(cat, 0) + 1
        )
    except Exception as e:
        import sys

        print(
            f"[PHASED ERROR] {inst.mnemonic} cat={cat}: {e}", file=sys.stderr
        )
        # Fall back to monolithic execute
        execute_phased._fallback_count += 1
        execute_phased._error_cats[cat] = (
            execute_phased._error_cats.get(cat, 0) + 1
        )
        inst.execute(xc, trace_data)

    total = execute_phased._phased_count + execute_phased._fallback_count
    if total % 1000 == 0 and total > 0:
        import sys

        print(
            f"[PHASED STATS] phased={execute_phased._phased_count} fallback={execute_phased._fallback_count} total={total}",
            file=sys.stderr,
        )

    return None


# Initialize counters on the function object
execute_phased._phased_count = 0
execute_phased._fallback_count = 0
execute_phased._phased_cats = {}
execute_phased._fallback_cats = {}
execute_phased._error_cats = {}


def _print_final_stats():
    """Print final phased execution stats at Python exit."""
    p = execute_phased._phased_count
    f = execute_phased._fallback_count
    if p + f > 0:
        import sys

        print(
            f"[PHASED FINAL] phased={p} fallback={f} total={p+f} ({100*p/(p+f):.1f}% phased)",
            file=sys.stderr,
        )
        print(
            f"[PHASED FINAL] Phased by category: {dict(sorted(execute_phased._phased_cats.items(), key=lambda x: -x[1]))}",
            file=sys.stderr,
        )
        print(
            f"[PHASED FINAL] Fallback by category (not compatible): {dict(sorted(execute_phased._fallback_cats.items(), key=lambda x: -x[1]))}",
            file=sys.stderr,
        )
        if execute_phased._error_cats:
            print(
                f"[PHASED FINAL] Fallback by category (compute error): {dict(sorted(execute_phased._error_cats.items(), key=lambda x: -x[1]))}",
                file=sys.stderr,
            )


import atexit

atexit.register(_print_final_stats)


# Keep these for backward compatibility / export
def read_operands(inst, xc):
    """Read operands for an instruction. Returns category-typed operands."""
    cat = getattr(inst, "category", None)
    if cat is None or cat not in _PHASE_A_DISPATCH:
        return None
    return _PHASE_A_DISPATCH[cat](inst, xc)


def write_results(xc, sandbox_or_result):
    """Legacy function - no longer used in new phased dispatch."""
    pass


# SandboxExecContext is kept for backward compat but deprecated
class SandboxExecContext:
    """Deprecated. Use the true phased dispatch instead."""

    def __init__(self, *args, **kwargs):
        raise DeprecationWarning(
            "SandboxExecContext is deprecated. Use execute_phased() "
            "with the true three-phase dispatch instead."
        )
