# phase_dataclasses.py — Per-category operand and result dataclasses
# for three-phase execution decomposition.
#
# Phase A (read_operands) produces an Operands dataclass.
# Phase B (compute) takes an Operands dataclass and produces a Result dataclass.
# Phase C (write_results) takes a Result dataclass and writes to ExecContext.
from dataclasses import (
    dataclass,
    field,
)
from enum import IntEnum

from .isa_config import VLEN
from typing import (
    Any,
    List,
    Optional,
)


class VecBits:
    """VLEN-wide bit-bundle with element-wise access.

    Backed by a single int. Provides element get/set similar to
    read_vec_element/write_vec_element in runtime.py.
    """

    def __init__(self, value: int = 0, vlen: int = VLEN, sew: int = 8):
        self._value = int(value)
        self._vlen = vlen
        self._sew = sew

    def get_element(self, i: int, sew: int = None) -> int:
        sew = sew or self._sew
        mask = (1 << sew) - 1
        return (self._value >> (i * sew)) & mask

    def set_element(self, i: int, val: int, sew: int = None) -> None:
        sew = sew or self._sew
        mask = (1 << sew) - 1
        self._value = (self._value & ~(mask << (i * sew))) | (
            (val & mask) << (i * sew)
        )

    @property
    def value(self) -> int:
        return self._value

    @value.setter
    def value(self, v: int) -> None:
        self._value = int(v)

    def to_list(self, sew: int = None) -> list:
        """Convert to list of element values (for backward compatibility)."""
        sew = sew or self._sew
        num_elements = self._vlen // sew
        return [self.get_element(i, sew) for i in range(num_elements)]

    @staticmethod
    def from_list(elements: list, vlen: int = VLEN, sew: int = 8) -> "VecBits":
        """Create VecBits from list of element values."""
        vb = VecBits(0, vlen, sew)
        for i, val in enumerate(elements):
            if i * sew < vlen:
                vb.set_element(i, val, sew)
        return vb

    @staticmethod
    def from_bytes(b: bytes, vlen: int = VLEN) -> "VecBits":
        """Create VecBits from bytes (little-endian, as stored by get_vec_reg)."""
        if not b:
            return VecBits(0, vlen)
        val = int.from_bytes(b[: vlen // 8], "little")
        return VecBits(val, vlen)

    def __eq__(self, other):
        if isinstance(other, VecBits):
            return self._value == other._value and self._vlen == other._vlen
        return NotImplemented

    def __repr__(self):
        return (
            f"VecBits(value={self._value}, vlen={self._vlen}, sew={self._sew})"
        )

    def __int__(self):
        return self._value


class TrapType(IntEnum):
    """Type of trap detected by compute() for trap-at-Commit mechanism."""

    NONE = 0
    ECALL = 1
    EBREAK = 2
    MRET = 3
    SRET = 4
    WFI = 5
    EXCEPTION = 6
    MNRET = 7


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
    src_val_1: int = 0


@dataclass
class LsuCboOperands:
    base: int = 0


@dataclass
class LsuPrefetchOperands:
    base: int = 0


@dataclass
class LsuCmPushPopRetOperands:
    sp: int = 0
    num_regs: int = 0
    stack_op: int = 0  # 0=push, 1=pop, 2=popret, 3=popretz
    src_val_0: int = 0  # generated prologue reads it; the phased arm uses sp


# --- FPU ---
@dataclass
class FpuRROperands:
    src_val_0: int = 0  # float stored as bits
    src_val_1: int = 0
    frm: int = 0  # dynamic rounding mode (fcsr[7:5]), SIG-B transport


@dataclass
class FpuRIOperands:
    src_val_0: int = 0
    frm: int = 0  # dynamic rounding mode (fcsr[7:5]), SIG-B transport


@dataclass
class FpuFMAOperands:
    src_val_0: int = 0
    src_val_1: int = 0
    src_val_2: int = 0
    frm: int = 0  # dynamic rounding mode (fcsr[7:5]), SIG-B transport


@dataclass
class FpuCompareOperands:
    src_val_0: int = 0
    src_val_1: int = 0


@dataclass
class FpuFloatToIntOperands:
    src_val_0: int = 0
    frm: int = 0  # dynamic rounding mode (fcsr[7:5]), SIG-B transport


@dataclass
class FpuIntToFloatOperands:
    src_val_0: int = 0
    frm: int = 0  # dynamic rounding mode (fcsr[7:5]), SIG-B transport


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
    jvt: int = 0  # JVT CSR value (cm.jalt); filled by _read_jump_jalr


@dataclass
class JumpCJOperands:
    pc_val: int = 0
    imm: int = 0
    jvt: int = 0  # JVT CSR value (cm.jt); filled by _read_jump_cj


@dataclass
class JumpCJROperands:
    src_val_0: int = 0


@dataclass
class JumpCmJaltOperands:
    npc_val: int = 0


# --- CSR ---
@dataclass
class CsrOperands:
    src_val_0: int = 0
    csr_val: int = 0
    csr_num: int = 0


# --- System ---
@dataclass
class SystemPrivOperands:
    priv_mode: int = 0
    mepc: int = 0
    sepc: int = 0
    mstatus: int = 0
    # Plan-set 2026-08-21 bad5: pre-extracted mstatus.TSR (bit 22) so
    # Sret.compute can raise the S-mode TSR=1 illegal-instruction fault
    # (RISC-V priv §3.1.6.4). ReadOperandBaseCL captures inst.mstatus_tsr.
    mstatus_tsr: int = 0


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
    csr_vl: int = 0


@dataclass
class SystemMiscStubOperands:
    pass


# --- Vector ---
@dataclass
class VecAluVVOperands:
    vec_src_0: "VecBits" = field(default_factory=lambda: VecBits())
    vec_src_1: "VecBits" = field(default_factory=lambda: VecBits())
    vl: int = 0
    vtype: int = 0
    vm: int = 0
    v0: "VecBits" = field(default_factory=lambda: VecBits())
    # Scalar operand of the VX/VI forms, which are categorized
    # VEC_ALU_VV: bodies read it as operands.scalar_val (vector
    # transform) or operands.src_val_0 (scalar-style prologues).
    # The Phase A reader fills both from the RS1 source when the
    # form declares one (V-2.5a); v0 and vec_src_2 are filled
    # there as well.
    scalar_val: int = 0
    src_val_0: int = 0
    # Third source of the FMA forms: transform rule 7 rewrites
    # xc.read_vec_element(vs3, ...) to operands.vec_src_2.
    vec_src_2: VecBits = field(default_factory=lambda: VecBits())
    # The OLD vd value (V-5b, V5-R2 (a)): the phased prologue
    # seeds result_vec from it, so elements outside a body's
    # write set keep their architectural values - the
    # monolithic bodies' whole-register preservation -
    # instead of the zero base the prologue used before.
    # Filled by the Phase A reader from the VD dest spec;
    # the dialect sources it from the pack's vd lanes
    # (operands_data[9..10]).
    vd: VecBits = field(default_factory=lambda: VecBits())


@dataclass
class VecAluVXOperands:
    scalar_val: int = 0
    vec_src: "VecBits" = field(default_factory=lambda: VecBits())
    vl: int = 0
    vtype: int = 0
    vm: int = 0
    v0: "VecBits" = field(default_factory=lambda: VecBits())


@dataclass
class VecMaskOperands:
    vec_src_0: "VecBits" = field(default_factory=lambda: VecBits())
    vec_src_1: "VecBits" = field(default_factory=lambda: VecBits())
    vl: int = 0
    v0: "VecBits" = field(default_factory=lambda: VecBits())


@dataclass
class VecWholeRegMoveOperands:
    vec_src: "VecBits" = field(default_factory=lambda: VecBits())


@dataclass
class VecScalarMoveOperands:
    scalar_val: int = 0
    vl: int = 0
    vtype: int = 0


@dataclass
class VecExtractToScalarOperands:
    # The fields the phased bodies read, in the transform's
    # own mapping (vs2 -> vec_src_1, reg 0 -> v0): completed
    # at V-5c, when the category's first classes were
    # admitted - the Phase A reader fills all four.
    vec_src_1: "VecBits" = field(default_factory=lambda: VecBits())
    v0: "VecBits" = field(default_factory=lambda: VecBits())
    vl: int = 0
    vtype: int = 0


@dataclass
class VecLsuUnitStrideLoadOperands:
    base: int = 0
    vl: int = 0
    v0: "VecBits" = field(default_factory=lambda: VecBits())
    # Fields the compute bodies read (authored in the VV idiom):
    # src_val_0/src_val_1 are the phased-read prologue values for
    # the RS1/RS2 sources, scalar_val is the transform target of
    # xc.get_int_reg, vtype carries the data width for the
    # indexed forms, and vec_src_1 is their index vector. The
    # Phase A reader fills every field (V-3a completion).
    src_val_0: int = 0
    src_val_1: int = 0
    scalar_val: int = 0
    vtype: int = 0
    vec_src_1: "VecBits" = field(default_factory=lambda: VecBits())


@dataclass
class VecLsuUnitStrideStoreOperands:
    base: int = 0
    vec_src: "VecBits" = field(default_factory=lambda: VecBits())
    vl: int = 0
    v0: "VecBits" = field(default_factory=lambda: VecBits())
    # See VecLsuUnitStrideLoadOperands: fields the compute
    # bodies read, filled by the Phase A reader (V-3a).
    # V-5e adds the strided/indexed stores' fields in the
    # load dataclass's shape: src_val_1 (the stride),
    # vtype (the indexed forms' sew derivation),
    # vec_src_1 (the index vector).
    src_val_0: int = 0
    src_val_1: int = 0
    scalar_val: int = 0
    vtype: int = 0
    vec_src_0: "VecBits" = field(default_factory=lambda: VecBits())
    vec_src_1: "VecBits" = field(default_factory=lambda: VecBits())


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
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class IntAluRIResult:
    result_0: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class LuiAuipcResult:
    result_0: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class IntAluCmMVSAResult:
    result_0: int = 0
    result_1: int = 0
    fault_detect: bool = False
    fault_type: int = 0


# --- LSU ---
@dataclass
class LsuEaResult:
    eff_addr: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class LsuStoreComputeResult:
    """Result from store compute(): EA + store data (no mem_write yet)."""

    eff_addr: int = 0
    store_data: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class LsuIntLoadResult:
    result_0: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class LsuIntStoreResult:
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class LsuFloatLoadResult:
    result_0: int = 0  # float bits
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class LsuFloatStoreResult:
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class LsuAtomicResult:
    result_0: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class LsuLrScResult:
    result_0: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class LsuCboResult:
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class LsuPrefetchResult:
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class LsuCmPushPopRetResult:
    result_0: int = 0  # new SP value
    new_npc: int = 0
    stack_op: int = 0
    num_regs: int = 0
    reg_list: list = field(
        default_factory=list
    )  # list of register indices to write
    reg_values: list = field(
        default_factory=list
    )  # values to write to those registers
    mem_base: int = 0  # base address for memory access
    fault_detect: bool = False
    fault_type: int = 0


# --- FPU ---
# D3 (2026-08-10): all FPU result dataclasses carry `flags` — the IEEE-754
# exception flags (NV/DZ/OF/UF/NX, see fp.py FFLAG_*) raised by the compute.
# The compare ops set NV (0x10); the fdiv helpers return _FpResult(bits,
# flags) which the generated compute wires through. Extractors forward it to
# ExtractedResult.flags → FUCompleteBundle.fp_flags → WriteBack OR-accrues
# into CSRFile fcsr.fflags (CSR 0x001).
@dataclass
class FpuRRResult:
    result_0: int = 0  # float bits
    flags: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class FpuRIResult:
    result_0: int = 0
    flags: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class FpuFMAResult:
    result_0: int = 0
    flags: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class FpuCompareResult:
    result_0: int = 0  # int result
    flags: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class FpuFloatToIntResult:
    result_0: int = 0  # int result
    flags: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class FpuIntToFloatResult:
    result_0: int = 0  # float bits
    flags: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class FpuFliResult:
    result_0: int = 0
    flags: int = 0
    fault_detect: bool = False
    fault_type: int = 0


# --- Branch ---
@dataclass
class BranchResult:
    new_npc: int = 0
    branch_taken: bool = False
    fault_detect: bool = False
    fault_type: int = 0


# --- Jump ---
@dataclass
class JumpJalResult:
    result_0: int = 0  # link register value
    new_npc: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class JumpJalrResult:
    result_0: int = 0
    new_npc: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class JumpCJResult:
    new_npc: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class JumpCJRResult:
    new_npc: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class JumpCmJaltResult:
    result_0: int = 0
    new_npc: int = 0
    fault_detect: bool = False
    fault_type: int = 0


# --- CSR ---
@dataclass
class CsrResult:
    result_0: int = 0
    new_csr_val: int = 0
    csr_num: int = 0
    fault_detect: bool = False
    fault_type: int = 0


# --- System ---
@dataclass
class SystemPrivResult:
    """Result for SYSTEM_PRIV instructions (ECALL/MRET/SRET/WFI).

    pyisa ADR 0002 refinement (2026-07-05):
      trap_detect/trap_type/trap_cause are DEPRECATED — kept as fields so
      the generated decoder code (isa_header.py) does not break, but
      _extract_system_priv IGNORES them. Unconditional trap TYPE comes from
      op_class (read by Commit directly from the Instruction object).
      Operand-dependent faults (illegal SRET from U-mode) are returned as
      fault_detect/fault_type.

      TODO (future pyisa round): update standard.isa template to stop
      generating trap_* assignments, then regenerate isa_header.py, then
      remove these deprecated fields entirely.
    """

    new_npc: int = 0
    # DEPRECATED — kept for generated-code compatibility; extractors ignore.
    trap_detect: bool = False
    trap_type: int = 0
    trap_cause: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class SystemFenceResult:
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class SystemFenceIResult:
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class SystemVsetvlResult:
    result_0: int = 0
    new_vtype: int = 0
    new_vl: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class SystemMiscStubResult:
    pass


# --- Vector ---
@dataclass
class VecAluVVResult:
    vec_result: "VecBits" = field(default_factory=lambda: VecBits())
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class VecAluVXResult:
    vec_result: "VecBits" = field(default_factory=lambda: VecBits())
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class VecMaskResult:
    vec_result: "VecBits" = field(default_factory=lambda: VecBits())
    int_result: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class VecWholeRegMoveResult:
    vec_result: "VecBits" = field(default_factory=lambda: VecBits())
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class VecScalarMoveResult:
    vec_result: "VecBits" = field(default_factory=lambda: VecBits())
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class VecExtractToScalarResult:
    result_0: int = 0
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class VecLsuUnitStrideLoadResult:
    eff_addrs: list = field(default_factory=list)
    elem_sizes: list = field(default_factory=list)
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class VecLsuUnitStrideStoreResult:
    eff_addrs: list = field(default_factory=list)
    elem_sizes: list = field(default_factory=list)
    store_data: list = field(default_factory=list)
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class VecLsuStubResult:
    fault_detect: bool = False
    fault_type: int = 0


@dataclass
class ExtractedResult:
    """Flat, arrayed format consumed by FUPool/fu_complete.

    Each category's extractor populates the relevant fields.
    Unused fields remain at their defaults.

    pyisa ADR 0002 refinement (2026-07-05):
      - trap_detect/trap_type/trap_cause REMOVED (replaced by fault_detect +
        op_class for unconditional trap TYPE read by Commit).
      - branch_mispredict ADDED (FUPool Branch cluster compares actual vs.
        predicted target from Instruction object metadata).
      - store_data ADDED (LSU store compute produces store_data alongside
        eff_addr; LSQ consumes it for the actual mem_write).
      - new_csr_val ADDED (CSR compute produces the new value to write to
        the CSR alongside result_0=old CSR value for rd; WriteBack fires
        wb_csr_write(csr_num, new_csr_val) — NOT result_data[0].data which
        is the old CSR value for rd).
    """

    dest_vals: list = field(default_factory=lambda: [0] * 2)  # MaxDestRegs
    eff_addr: int = 0
    store_data: int = 0
    branch_taken: bool = False
    branch_mispredict: bool = False
    actual_target: int = 0
    fault_detect: bool = False
    fault_type: int = 0
    new_csr_val: int = 0
    # D3: IEEE-754 FPU exception flags (NV/DZ/OF/UF/NX) raised by the FPU
    # compute. FUPool copies it to FUCompleteBundle.fp_flags; WriteBack
    # OR-accrues it into CSRFile fcsr.fflags (CSR 0x001).
    flags: int = 0
