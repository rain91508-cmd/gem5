# phase_dataclasses.py — Per-category operand and result dataclasses
# for three-phase execution decomposition.
#
# Phase A (read_operands) produces an Operands dataclass.
# Phase B (compute) takes an Operands dataclass and produces a Result dataclass.
# Phase C (write_results) takes a Result dataclass and writes to ExecContext.
from dataclasses import dataclass, field
from typing import Optional, List, Any


# ============================================================
# Operand dataclasses (Phase A output → Phase B input)
# ============================================================

# --- Int ALU ---
@dataclass
class IntAluRROperands:
    src_val_0: int = 0
    src_val_1: int = 0

@dataclass
class IntAluRIOperands:
    src_val_0: int = 0
    imm: int = 0

@dataclass
class LuiAuipcOperands:
    pc_val: int = 0
    imm: int = 0

@dataclass
class IntAluCmMVSAOperands:
    src_val_0: int = 0
    src_val_1: int = 0

# --- LSU ---
@dataclass
class LsuIntLoadOperands:
    src_val_0: int = 0  # base register value

@dataclass
class LsuIntStoreOperands:
    src_val_0: int = 0  # base register value
    src_val_1: int = 0  # store data value

@dataclass
class LsuFloatLoadOperands:
    src_val_0: int = 0  # base register value

@dataclass
class LsuFloatStoreOperands:
    src_val_0: int = 0  # base register value
    src_val_1: int = 0  # float store data (bits)

@dataclass
class LsuAtomicOperands:
    src_val_0: int = 0
    src_val_1: int = 0

@dataclass
class LsuLrScOperands:
    src_val_0: int = 0

@dataclass
class LsuCboOperands:
    base: int = 0

@dataclass
class LsuPrefetchOperands:
    base: int = 0

@dataclass
class LsuCmPushPopRetOperands:
    sp: int = 0

# --- FPU ---
@dataclass
class FpuRROperands:
    src_val_0: int = 0  # float stored as bits
    src_val_1: int = 0

@dataclass
class FpuRIOperands:
    src_val_0: int = 0

@dataclass
class FpuFMAOperands:
    src_val_0: int = 0
    src_val_1: int = 0
    src_val_2: int = 0

@dataclass
class FpuCompareOperands:
    src_val_0: int = 0
    src_val_1: int = 0

@dataclass
class FpuFloatToIntOperands:
    src_val_0: int = 0

@dataclass
class FpuIntToFloatOperands:
    src_val_0: int = 0

@dataclass
class FpuFmvpDxOperands:
    src_val_0: int = 0
    src_val_1: int = 0

@dataclass
class FpuFcvtLdOperands:
    float_val: int = 0
    int_val: int = 0

@dataclass
class FpuFliOperands:
    imm: int = 0

# --- Branch ---
@dataclass
class BranchOperands:
    src_val_0: int = 0
    src_val_1: int = 0
    pc_val: int = 0
    npc_val: int = 0
    imm: int = 0

# --- Jump ---
@dataclass
class JumpJalOperands:
    pc_val: int = 0
    npc_val: int = 0
    imm: int = 0

@dataclass
class JumpJalrOperands:
    src_val_0: int = 0
    npc_val: int = 0
    imm: int = 0

@dataclass
class JumpCJOperands:
    pc_val: int = 0
    imm: int = 0

@dataclass
class JumpCJROperands:
    src_val_0: int = 0

@dataclass
class JumpCmJaltOperands:
    npc_val: int = 0

# --- CSR ---
@dataclass
class CsrOperands:
    src_val: int = 0
    csr_val: int = 0
    csr_num: int = 0

# --- System ---
@dataclass
class SystemPrivOperands:
    pass

@dataclass
class SystemFenceOperands:
    succ: int = 0
    pred: int = 0
    fm: int = 0

@dataclass
class SystemFenceIOperands:
    pass

@dataclass
class SystemVsetvlOperands:
    src_val_0: int = 0
    src_val_1: int = 0
    vtype_val: int = 0

@dataclass
class SystemMiscStubOperands:
    pass

# --- Vector ---
@dataclass
class VecAluVVOperands:
    vec_src_0: list = field(default_factory=list)
    vec_src_1: list = field(default_factory=list)
    vl: int = 0
    vtype: int = 0
    vm: int = 0

@dataclass
class VecAluVXOperands:
    scalar_val: int = 0
    vec_src: list = field(default_factory=list)
    vl: int = 0
    vtype: int = 0
    vm: int = 0

@dataclass
class VecMaskOperands:
    vec_src_0: list = field(default_factory=list)
    vec_src_1: list = field(default_factory=list)
    vl: int = 0

@dataclass
class VecWholeRegMoveOperands:
    vec_src: list = field(default_factory=list)

@dataclass
class VecScalarMoveOperands:
    scalar_val: int = 0
    vl: int = 0
    vtype: int = 0

@dataclass
class VecExtractToScalarOperands:
    vec_src: list = field(default_factory=list)
    vtype: int = 0

@dataclass
class VecLsuUnitStrideLoadOperands:
    base: int = 0
    vl: int = 0

@dataclass
class VecLsuUnitStrideStoreOperands:
    base: int = 0
    vec_src: list = field(default_factory=list)
    vl: int = 0

@dataclass
class VecLsuStubOperands:
    pass


# ============================================================
# Result dataclasses (Phase B output → Phase C input)
# ============================================================

# --- Int ALU ---
@dataclass
class IntAluRRResult:
    result_0: int = 0

@dataclass
class IntAluRIResult:
    result_0: int = 0

@dataclass
class LuiAuipcResult:
    result_0: int = 0

@dataclass
class IntAluCmMVSAResult:
    result_0: int = 0
    result_1: int = 0

# --- LSU ---
@dataclass
class LsuEaResult:
    eff_addr: int = 0

@dataclass
class LsuStoreComputeResult:
    """Result from store compute(): EA + store data (no mem_write yet)."""
    eff_addr: int = 0
    store_data: int = 0

@dataclass
class LsuIntLoadResult:
    result_0: int = 0

@dataclass
class LsuIntStoreResult:
    pass

@dataclass
class LsuFloatLoadResult:
    result_0: int = 0  # float bits

@dataclass
class LsuFloatStoreResult:
    pass

@dataclass
class LsuAtomicResult:
    result_0: int = 0

@dataclass
class LsuLrScResult:
    result_0: int = 0

@dataclass
class LsuCboResult:
    pass

@dataclass
class LsuPrefetchResult:
    pass

@dataclass
class LsuCmPushPopRetResult:
    result_0: int = 0
    new_npc: int = 0

# --- FPU ---
@dataclass
class FpuRRResult:
    result_0: int = 0  # float bits

@dataclass
class FpuRIResult:
    result_0: int = 0

@dataclass
class FpuFMAResult:
    result_0: int = 0

@dataclass
class FpuCompareResult:
    result_0: int = 0  # int result

@dataclass
class FpuFloatToIntResult:
    result_0: int = 0  # int result

@dataclass
class FpuIntToFloatResult:
    result_0: int = 0  # float bits

@dataclass
class FpuFmvpDxResult:
    result_0: int = 0

@dataclass
class FpuFcvtLdResult:
    result_0: int = 0

@dataclass
class FpuFliResult:
    result_0: int = 0

# --- Branch ---
@dataclass
class BranchResult:
    new_npc: int = 0

# --- Jump ---
@dataclass
class JumpJalResult:
    result_0: int = 0  # link register value
    new_npc: int = 0

@dataclass
class JumpJalrResult:
    result_0: int = 0
    new_npc: int = 0

@dataclass
class JumpCJResult:
    new_npc: int = 0

@dataclass
class JumpCJRResult:
    new_npc: int = 0

@dataclass
class JumpCmJaltResult:
    result_0: int = 0
    new_npc: int = 0

# --- CSR ---
@dataclass
class CsrResult:
    result_0: int = 0
    new_csr_val: int = 0
    csr_num: int = 0

# --- System ---
@dataclass
class SystemPrivResult:
    new_npc: int = 0

@dataclass
class SystemFenceResult:
    pass

@dataclass
class SystemFenceIResult:
    pass

@dataclass
class SystemVsetvlResult:
    result_0: int = 0
    new_vtype: int = 0

@dataclass
class SystemMiscStubResult:
    pass

# --- Vector ---
@dataclass
class VecAluVVResult:
    vec_result: list = field(default_factory=list)

@dataclass
class VecAluVXResult:
    vec_result: list = field(default_factory=list)

@dataclass
class VecMaskResult:
    vec_result: list = field(default_factory=list)
    int_result: int = 0

@dataclass
class VecWholeRegMoveResult:
    vec_result: list = field(default_factory=list)

@dataclass
class VecScalarMoveResult:
    vec_result: list = field(default_factory=list)

@dataclass
class VecExtractToScalarResult:
    result_0: int = 0

@dataclass
class VecLsuUnitStrideLoadResult:
    vec_result: list = field(default_factory=list)

@dataclass
class VecLsuUnitStrideStoreResult:
    pass

@dataclass
class VecLsuStubResult:
    pass
