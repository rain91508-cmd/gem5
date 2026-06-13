# phase_executor.py — Three-phase execution dispatcher
#
# Phase A: read_operands(inst, xc) → CategoryOperands
# Phase B: inst.compute(operands) → CategoryResult
# Phase B2 (LSU only): mem_access(xc, result, inst) → CategoryResult
# Phase C: write_results(inst, xc, result) → None

from .phase_dataclasses import (
    # Operand dataclasses
    IntAluRROperands, IntAluRIOperands, LuiAuipcOperands, IntAluCmMVSAOperands,
    LsuIntLoadOperands, LsuIntStoreOperands, LsuFloatLoadOperands, LsuFloatStoreOperands,
    LsuAtomicOperands, LsuLrScOperands, LsuCboOperands, LsuPrefetchOperands,
    LsuCmPushPopRetOperands,
    FpuRROperands, FpuRIOperands, FpuFMAOperands, FpuCompareOperands,
    FpuFloatToIntOperands, FpuIntToFloatOperands, FpuFmvpDxOperands,
    FpuFcvtLdOperands, FpuFliOperands,
    BranchOperands, JumpJalOperands, JumpJalrOperands,
    JumpCJOperands, JumpCJROperands, JumpCmJaltOperands,
    CsrOperands, SystemPrivOperands, SystemFenceOperands,
    SystemFenceIOperands, SystemVsetvlOperands, SystemMiscStubOperands,
    VecAluVVOperands, VecAluVXOperands, VecMaskOperands,
    VecWholeRegMoveOperands, VecScalarMoveOperands, VecExtractToScalarOperands,
    VecLsuUnitStrideLoadOperands, VecLsuUnitStrideStoreOperands, VecLsuStubOperands,
    # Result dataclasses
    IntAluRRResult, IntAluRIResult, LuiAuipcResult, IntAluCmMVSAResult,
    LsuEaResult, LsuIntLoadResult, LsuIntStoreResult,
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


# ============================================================
# InstructionCategory enum (kept for backward compatibility)
# ============================================================

from enum import IntEnum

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
    'INT_ALU_RR': InstructionCategory.INT_ALU_RR,
    'INT_ALU_RI': InstructionCategory.INT_ALU_RI,
    'LSU_INT_LOAD': InstructionCategory.LSU_INT_LOAD,
    'LSU_INT_STORE': InstructionCategory.LSU_INT_STORE,
    'FPU_RR': InstructionCategory.FPU_RR,
    'FPU_RI': InstructionCategory.FPU_RI,
    'FPU_FMA': InstructionCategory.FPU_FMA,
    'FPU_COMPARE': InstructionCategory.FPU_COMPARE,
    'FPU_FLOAT_TO_INT': InstructionCategory.FPU_FLOAT_TO_INT,
    'FPU_INT_TO_FLOAT': InstructionCategory.FPU_INT_TO_FLOAT,
    'LSU_FLOAT_LOAD': InstructionCategory.LSU_FLOAT_LOAD,
    'LSU_FLOAT_STORE': InstructionCategory.LSU_FLOAT_STORE,
    'LSU_ATOMIC': InstructionCategory.LSU_ATOMIC,
    'LSU_LR_SC': InstructionCategory.LSU_LR_SC,
    'BRANCH': InstructionCategory.BRANCH,
    'JUMP_JAL': InstructionCategory.JUMP_JAL,
    'JUMP_JALR': InstructionCategory.JUMP_JALR,
    'JUMP_CJ': InstructionCategory.JUMP_CJ,
    'JUMP_CJR': InstructionCategory.JUMP_CJR,
    'LUI_AUIPC': InstructionCategory.LUI_AUIPC,
    'CSR': InstructionCategory.CSR,
    'SYSTEM_PRIV': InstructionCategory.SYSTEM_PRIV,
    'SYSTEM_FENCE': InstructionCategory.SYSTEM_FENCE,
    'SYSTEM_FENCE_I': InstructionCategory.SYSTEM_FENCE_I,
    'VEC_ALU_VV': InstructionCategory.VEC_ALU_VV,
    'VEC_ALU_VX': InstructionCategory.VEC_ALU_VX,
    'VEC_MASK': InstructionCategory.VEC_MASK,
    'VEC_LSU_UNIT_STRIDE_LOAD': InstructionCategory.VEC_LSU_UNIT_STRIDE_LOAD,
    'VEC_LSU_UNIT_STRIDE_STORE': InstructionCategory.VEC_LSU_UNIT_STRIDE_STORE,
}


def get_instruction_category(inst):
    """Get the instruction category from the generated category attribute."""
    cat_str = getattr(inst, 'category', None)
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
    )

def _read_fpu_rr(inst, xc):
    return FpuRROperands(
        src_val_0=xc.get_float_reg(inst.get_src_reg_idx(0)),
        src_val_1=xc.get_float_reg(inst.get_src_reg_idx(1)),
    )

def _read_fpu_ri(inst, xc):
    return FpuRIOperands(
        src_val_0=xc.get_float_reg(inst.get_src_reg_idx(0)),
    )

def _read_fpu_fma(inst, xc):
    return FpuFMAOperands(
        src_val_0=xc.get_float_reg(inst.get_src_reg_idx(0)),
        src_val_1=xc.get_float_reg(inst.get_src_reg_idx(1)),
        src_val_2=xc.get_float_reg(inst.get_src_reg_idx(2)),
    )

def _read_fpu_compare(inst, xc):
    return FpuCompareOperands(
        src_val_0=xc.get_float_reg(inst.get_src_reg_idx(0)),
        src_val_1=xc.get_float_reg(inst.get_src_reg_idx(1)),
    )

def _read_fpu_float_to_int(inst, xc):
    return FpuFloatToIntOperands(
        src_val_0=xc.get_float_reg(inst.get_src_reg_idx(0)),
    )

def _read_fpu_int_to_float(inst, xc):
    return FpuIntToFloatOperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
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
    return JumpJalrOperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
        npc_val=xc.get_npc(),
        imm=inst.imm,
    )

def _read_jump_cj(inst, xc):
    return JumpCJOperands(
        pc_val=xc.get_pc(),
        imm=inst.imm,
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
    return CsrOperands(src_val=src_val, csr_val=csr_val, csr_num=csr_num)

def _read_system_priv(inst, xc):
    return SystemPrivOperands()

def _read_system_fence(inst, xc):
    from pyisa.riscv.runtime import bits
    succ = bits(inst.machInst, 23, 20)
    pred = bits(inst.machInst, 27, 24)
    fm = bits(inst.machInst, 31, 28)
    return SystemFenceOperands(succ=succ, pred=pred, fm=fm)

def _read_system_fence_i(inst, xc):
    return SystemFenceIOperands()

def _read_system_vsetvl(inst, xc):
    return SystemVsetvlOperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
        src_val_1=xc.get_int_reg(inst.get_src_reg_idx(1)) if inst.numSrcRegs > 1 else 0,
        vtype_val=0,  # Will be read from CSR in compute
    )

def _read_system_misc_stub(inst, xc):
    return SystemMiscStubOperands()


# ============================================================
# Phase B2: Memory Access (LSU only)
# ============================================================

def _mem_access_int_load(xc, compute_result, inst):
    """Phase B2: perform memory read using EA from compute."""
    mem_size = getattr(inst, 'mem_size', 8)
    mem_data = xc.mem_read(compute_result.eff_addr, mem_size)
    return LsuIntLoadResult(result_0=mem_data)

def _mem_access_int_store(xc, compute_result, inst):
    """Phase B2: perform memory write using EA and store_data from compute."""
    mem_size = getattr(inst, 'mem_size', 8)
    xc.mem_write(compute_result.eff_addr, mem_size, compute_result.store_data)
    return LsuIntStoreResult()

def _mem_access_float_load(xc, compute_result, inst):
    """Phase B2: perform float memory read using EA from compute."""
    mem_size = getattr(inst, 'mem_size', 8)
    mem_data = xc.mem_read(compute_result.eff_addr, mem_size)
    return LsuFloatLoadResult(result_0=mem_data)

def _mem_access_float_store(xc, compute_result, inst):
    """Phase B2: perform float memory write using EA and store_data from compute."""
    mem_size = getattr(inst, 'mem_size', 8)
    xc.mem_write(compute_result.eff_addr, mem_size, compute_result.store_data)
    return LsuFloatStoreResult()

def _mem_access_atomic(xc, compute_result, inst):
    """Phase B2: perform atomic RMW using EA from compute."""
    # For atomic ops, fall back to execute() since they need
    # complex LR/SC reservation handling
    inst.execute(xc)
    return LsuAtomicResult()

def _mem_access_lr_sc(xc, compute_result, inst):
    """Phase B2: perform LR/SC using EA from compute."""
    inst.execute(xc)
    return LsuLrScResult()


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
    """Write NPC for system instructions."""
    if result.new_npc != 0:
        xc.set_npc(result.new_npc)

def _write_system_fence(inst, xc, result):
    """Execute fence."""
    inst.execute(xc)

def _write_system_fence_i(inst, xc, result):
    """Execute fence.i."""
    inst.execute(xc)

def _write_system_vsetvl(inst, xc, result):
    """Write vsetvl result."""
    xc.set_int_reg(inst.get_dest_reg_idx(0), result.result_0)
    if result.new_vtype != 0:
        xc.setMiscReg(0x0C1, result.new_vtype)  # MISCREG_VTYPE

def _write_system_misc_stub(inst, xc, result):
    """Execute misc system stub."""
    inst.execute(xc)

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
    'INT_ALU_RR': _read_int_alu_rr,
    'INT_ALU_CM_MV': _read_int_alu_rr,  # C_MV: 1 src, uses same reader with guard
    'INT_ALU_RI': _read_int_alu_ri,
    'LUI_AUIPC': _read_lui_auipc,
    'LSU_INT_LOAD': _read_lsu_int_load,
    'LSU_INT_STORE': _read_lsu_int_store,
    'LSU_FLOAT_LOAD': _read_lsu_float_load,
    'LSU_FLOAT_STORE': _read_lsu_float_store,
    'LSU_ATOMIC': _read_lsu_atomic,
    'LSU_LR_SC': _read_lsu_lr_sc,
    'FPU_RR': _read_fpu_rr,
    'FPU_RI': _read_fpu_ri,
    'FPU_FMA': _read_fpu_fma,
    'FPU_COMPARE': _read_fpu_compare,
    'FPU_FLOAT_TO_INT': _read_fpu_float_to_int,
    'FPU_INT_TO_FLOAT': _read_fpu_int_to_float,
    'BRANCH': _read_branch,
    'JUMP_JAL': _read_jump_jal,
    'JUMP_JALR': _read_jump_jalr,
    'JUMP_CJ': _read_jump_cj,
    'JUMP_CJR': _read_jump_cjr,
    'CSR': _read_csr,
    'SYSTEM_PRIV': _read_system_priv,
    'SYSTEM_FENCE': _read_system_fence,
    'SYSTEM_FENCE_I': _read_system_fence_i,
    'SYSTEM_VSETVL': _read_system_vsetvl,
    'SYSTEM_MISC_STUB': _read_system_misc_stub,
}

_PHASE_B2_DISPATCH = {
    'LSU_INT_LOAD': _mem_access_int_load,
    'LSU_INT_STORE': _mem_access_int_store,
    'LSU_FLOAT_LOAD': _mem_access_float_load,
    'LSU_FLOAT_STORE': _mem_access_float_store,
    'LSU_ATOMIC': _mem_access_atomic,
    'LSU_LR_SC': _mem_access_lr_sc,
}

_PHASE_C_DISPATCH = {
    'INT_ALU_RR': _write_int_1d,
    'INT_ALU_CM_MV': _write_int_1d,  # C_MV: same write as INT_ALU_RR
    'INT_ALU_RI': _write_int_1d,
    'LUI_AUIPC': _write_int_1d,
    'LSU_INT_LOAD': _write_lsu_int_load,
    'LSU_INT_STORE': _write_lsu_int_store,
    'LSU_FLOAT_LOAD': _write_lsu_float_load,
    'LSU_FLOAT_STORE': _write_lsu_float_store,
    'LSU_ATOMIC': _write_lsu_atomic,
    'LSU_LR_SC': _write_lsu_lr_sc,
    'FPU_RR': _write_float_1d,
    'FPU_RI': _write_float_1d,
    'FPU_FMA': _write_float_1d,
    'FPU_COMPARE': _write_int_1d,
    'FPU_FLOAT_TO_INT': _write_int_1d,
    'FPU_INT_TO_FLOAT': _write_float_1d,
    'BRANCH': _write_branch,
    'JUMP_JAL': _write_jump_jal,
    'JUMP_JALR': _write_jump_jalr,
    'JUMP_CJ': _write_jump_cj,
    'JUMP_CJR': _write_jump_cjr,
    'CSR': _write_csr,
    'SYSTEM_PRIV': _write_system_priv,
    'SYSTEM_FENCE': _write_system_fence,
    'SYSTEM_FENCE_I': _write_system_fence_i,
    'SYSTEM_VSETVL': _write_system_vsetvl,
    'SYSTEM_MISC_STUB': _write_system_misc_stub,
}


# ============================================================
# Main Entry Point
# ============================================================

# Categories where compute() is pure and the true phased dispatch works.
# Other categories fall back to monolithic execute().
# Start conservative — only categories verified to work correctly.
_PHASED_COMPATIBLE_CATEGORIES = {
    'INT_ALU_RR', 'INT_ALU_RI', 'INT_ALU_CM_MV', 'LUI_AUIPC',
    'BRANCH',
    'JUMP_JAL', 'JUMP_JALR', 'JUMP_CJ', 'JUMP_CJR',
    'FPU_RR', 'FPU_RI', 'FPU_FMA',
    'FPU_COMPARE', 'FPU_FLOAT_TO_INT', 'FPU_INT_TO_FLOAT',
    'LSU_INT_LOAD', 'LSU_INT_STORE',
    'LSU_FLOAT_LOAD', 'LSU_FLOAT_STORE',
}


def execute_phased(inst, xc, trace_data=None):
    """Execute an instruction using three-phase decomposition.

    Phase A: Read operands from xc → CategoryOperands
    Phase B: inst.compute(operands) → CategoryResult
    Phase B2 (LSU only): Memory access → CategoryResult
    Phase C: Write results to xc

    Falls back to inst.execute(xc) for categories where compute()
    is not yet pure (CSR, system, LSU, vector, etc.).
    """
    cat = getattr(inst, 'category', None)

    if cat is None or cat not in _PHASED_COMPATIBLE_CATEGORIES:
        # Fallback to monolithic execute for incompatible categories
        execute_phased._fallback_count += 1
        execute_phased._fallback_cats[cat] = execute_phased._fallback_cats.get(cat, 0) + 1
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
        execute_phased._phased_cats[cat] = execute_phased._phased_cats.get(cat, 0) + 1
    except Exception as e:
        import sys
        print(f"[PHASED ERROR] {inst.mnemonic} cat={cat}: {e}", file=sys.stderr)
        # Fall back to monolithic execute
        execute_phased._fallback_count += 1
        execute_phased._error_cats[cat] = execute_phased._error_cats.get(cat, 0) + 1
        inst.execute(xc, trace_data)

    total = execute_phased._phased_count + execute_phased._fallback_count
    if total % 1000 == 0 and total > 0:
        import sys
        print(f"[PHASED STATS] phased={execute_phased._phased_count} fallback={execute_phased._fallback_count} total={total}", file=sys.stderr)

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
        print(f"[PHASED FINAL] phased={p} fallback={f} total={p+f} ({100*p/(p+f):.1f}% phased)", file=sys.stderr)
        print(f"[PHASED FINAL] Phased by category: {dict(sorted(execute_phased._phased_cats.items(), key=lambda x: -x[1]))}", file=sys.stderr)
        print(f"[PHASED FINAL] Fallback by category (not compatible): {dict(sorted(execute_phased._fallback_cats.items(), key=lambda x: -x[1]))}", file=sys.stderr)
        if execute_phased._error_cats:
            print(f"[PHASED FINAL] Fallback by category (compute error): {dict(sorted(execute_phased._error_cats.items(), key=lambda x: -x[1]))}", file=sys.stderr)

import atexit
atexit.register(_print_final_stats)


# Keep these for backward compatibility / export
def read_operands(inst, xc):
    """Read operands for an instruction. Returns category-typed operands."""
    cat = getattr(inst, 'category', None)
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
