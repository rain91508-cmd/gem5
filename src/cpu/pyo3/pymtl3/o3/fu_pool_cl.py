"""FUPoolCL — Functional Unit Pool CL component (Phase B compute owner).

Spec reference: FUPool_Block_Spec.md (all sections)

5 separated clusters (Int, Float, Branch, Vector, Mem) per ADR 0008.
Each cluster has dedicated FUs. All FUs are modeled as fully pipelined
shift-registers (grilling session decision 2026-07-05, CONTEXT.md
"Fully pipelined FUs"). No unitBusy gate — getUnit uses
`in_flight < pipeline_depth` as the free condition.

5-Layer Design Pattern (pymtl3-modeling skill):
  Layer 1: CalleeIfcCL methods (getUnit, fu_operand, freeFU) → pending_*
  Layer 2-4: @update_once — fire fu_complete + fu_or_lsq_done_idx
  Layer 5: @update_ff — shift pipelines, commit allocations

Lazy squash (grilling decision): no eager-free; squashed=true flag flows
through pipeline to fu_complete_squashed.

Completion overflow FIFO in WriteBack (ADR 0014): FUPool fires all
completions per cycle without internal buffering.

cl_checker --fv-strict compliance:
  - All @update_ff loops use range(s.cfg_*) with compile-time bounds
  - No getattr() inside @update_ff — explicit per-cluster code
  - const_func helpers for state initialization
  - R17 reset values match construct init
"""

import os
import sys
from enum import Enum
from types import SimpleNamespace

# DEBUG: verify env var is loaded
if os.environ.get("BGE_DEBUG"):
    print("[FU_POOL_LOAD] BGE_DEBUG is set, module loaded", flush=True)

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

# pyisa path for phase_dataclasses imports
_pyisa_dir = os.path.join(_pymtl3_dir, "pyisa")
if _pyisa_dir not in sys.path:
    sys.path.insert(0, _pyisa_dir)

from pyisa.riscv.fp import FPUStatus

# D4: Module-level imports for per-category Operands dataclasses
from pyisa.riscv.phase_dataclasses import (
    BranchOperands,
    CsrOperands,
    FpuCompareOperands,
    FpuFliOperands,
    FpuFloatToIntOperands,
    FpuFMAOperands,
    FpuIntToFloatOperands,
    FpuRIOperands,
    FpuRROperands,
    IntAluCmMVSAOperands,
    IntAluRIOperands,
    IntAluRROperands,
    JumpCJOperands,
    JumpCJROperands,
    JumpCmJaltOperands,
    JumpJalOperands,
    JumpJalrOperands,
    LsuAtomicOperands,
    LsuFloatLoadOperands,
    LsuFloatStoreOperands,
    LsuIntLoadOperands,
    LsuIntStoreOperands,
    LsuLrScOperands,
    LuiAuipcOperands,
    SystemFenceIOperands,
    SystemFenceOperands,
    SystemMiscStubOperands,
    SystemPrivOperands,
    SystemVsetvlOperands,
    VecAluVVOperands,
    VecAluVXOperands,
    VecExtractToScalarOperands,
    VecLsuStubOperands,
    VecLsuUnitStrideLoadOperands,
    VecLsuUnitStrideStoreOperands,
    VecMaskOperands,
    VecScalarMoveOperands,
    VecWholeRegMoveOperands,
)
from pyisa.riscv.riscv_isa import RiscvISA
from pyisa.riscv.runtime import IllegalInstFault
from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
    update_once,
)

from .csr_file_cl import (
    FP_FCSR,
    FP_FFLAGS,
    FP_FRM,
    legalize_misa_storage,
    legalize_mstatus_storage,
    misa_seed_for_num_arch_int_regs,
    MISCREG_PRV_KEY,
    TRIGGER_TYPE_MCONTROL,
    TRIGGER_TYPE_MCONTROL6,
)
from .interfaces.fu_alloc_ifc import (
    FUAllocReq,
    FUAllocResp,
    FUFreeReq,
)
from .interfaces.fu_complete_ifc import (
    FUCompleteBundle,
    FUDestResult,
    ROInstExecutedReq,
)
from .interfaces.fu_operand_ifc import FUOperandReq
from .interfaces.iq_issue_ifc import MemUopType
from .params import O3Params as P


# R33: Use Enum instead of string literals for cluster names.
class Cluster(Enum):
    INT = "int"
    FLOAT = "float"
    BRANCH = "branch"
    VECTOR = "vector"
    MEM = "mem"


def _trigger_match_fault(inst, eff_addr, uop_type):
    """Return (mcause, tval) for a matched MCONTROL trigger, else (0, 0).

    plan-set Problem 1 (GRILL DECISION 1): full MCONTROL hardware
    breakpoints. Called at FUPool execute time with the trigger snapshot
    that ReadOperandCL stamped on the instruction (inst.trigger_snapshot,
    from CSRFileCL.read_triggers — committed trigger state, so a trigger
    armed by a prior CSR write is always visible to younger instructions
    re-executed after the write's serialize-after squash).

    Semantics (Spike triggers.cc / debug_defines.h):
      - tdata1.type ∈ {2 (MCONTROL), 6 (MCONTROL6)}: active trigger.
      - action == 0 (breakpoint): the only action that raises a trap in
        M-mode (action=1 debug-mode needs dmode).
      - Mode enable: trigger's m/s/u bit must match the current priv.
      - execute trigger matches the instruction FETCH address (inst.pc);
        load/store triggers match the LSU effective address (eff_addr),
        gated by the mem uop type (LDA/AMO → load; STA/SC → store).

    Returns (RiscvISA.FAULT_TYPE_BREAKPOINT, tval) on match — tval is the
    F1 tval class-table breakpoint value: fault PC for an execute trigger,
    EA for a load/store trigger (Spike take_trigger_action's
    breakpoint_tval) — else (0, 0).
    """
    snapshot = getattr(inst, "trigger_snapshot", None)
    if not snapshot:
        return 0, 0
    priv = getattr(inst, "priv_mode", RiscvISA.PRV_M)
    pc = getattr(inst, "pc", 0)
    op = None
    if uop_type is not None:
        if uop_type in (MemUopType.LDA, MemUopType.AMO):
            op = "load"
        elif uop_type in (MemUopType.STA, MemUopType.SC):
            op = "store"
    for slot in snapshot:
        tdata1 = slot.get("tdata1", 0)
        t = (tdata1 >> 60) & 0xF
        if t not in (TRIGGER_TYPE_MCONTROL, TRIGGER_TYPE_MCONTROL6):
            continue
        # Mode enable check (m/s/u bits at 6/4/3).
        if priv == RiscvISA.PRV_U and not ((tdata1 >> 3) & 1):
            continue
        if priv == RiscvISA.PRV_S and not ((tdata1 >> 4) & 1):
            continue
        if priv == RiscvISA.PRV_M and not ((tdata1 >> 6) & 1):
            continue
        # Only action=breakpoint raises an M-mode trap.
        if ((tdata1 >> 12) & 0xF) != 0:
            continue
        execute = (tdata1 >> 2) & 1
        store = (tdata1 >> 1) & 1
        load = tdata1 & 1
        tdata2 = slot.get("tdata2", 0)
        if execute and pc == tdata2:
            return RiscvISA.FAULT_TYPE_BREAKPOINT, pc
        if op == "load" and load and eff_addr == tdata2:
            return RiscvISA.FAULT_TYPE_BREAKPOINT, eff_addr
        if op == "store" and store and eff_addr == tdata2:
            return RiscvISA.FAULT_TYPE_BREAKPOINT, eff_addr
    return 0, 0


def _tval_insn_encoding(inst):
    """F1 tval class table: the illegal-instruction tval — the zero-extended
    instruction encoding (Spike `insn.bits()`).

    The carried word (ri_inst_static_opcode / machInst) is the 32-bit
    fetch-window read at the instruction's first byte
    (per_thread_fetch_cl._extract_inst), so a 16-bit RVC instruction must be
    masked to its low half — the same normalization the cosim readout
    applies to .encoding (cosim_cl_readout.mask_encoding). The length rule
    (low 2 bits != 0b11 ⇒ 2 bytes) is the fetch's own
    (per_thread_fetch_cl.py: `inst_size = 2 if (hw & 0x3) != 0x3 else 4`)
    and Spike's.
    """
    _w = int(getattr(inst, "machInst", 0)) & 0xFFFFFFFF
    return _w & (0xFFFF if (_w & 0x3) != 0x3 else 0xFFFFFFFF)


def _fsgnj_spec_check(inst_name, fs1_bits, fs2_bits, actual_fd):
    """BGE_DEBUG: verify an fsgnj-family compute against RISC-V spec §8.4.

    Called only for Fsgnj*/Fsgnjn*/Fsgnjx* instruction names. Prints a
    comparison line; returns True on match, False on mismatch.

    Spec formulas (sign_mask per FLEN; s=0x80000000, d=0x8000000000000000,
    h=0x8000). Magnitude ALWAYS from rs1; only the sign bit varies:
      FSGNJ:  Fd = (Fs2 & sign_mask) | (Fs1 & ~sign_mask)   (sign from rs2)
      FSGNJN: Fd = ((~Fs2) & sign_mask) | (Fs1 & ~sign_mask) (negated sign rs2)
      FSGNJX: Fd = ((Fs1^Fs2) & sign_mask) | (Fs1 & ~sign_mask) (XOR signs)
    (Cross-checked against Spike gold: fsgnj.d(0x123456789abcdef0,
    0xffffffffffffffff) = 0x923456789abcdef0.)
    """
    suffix = inst_name.rsplit("_", 1)[-1]  # 's' | 'd' | 'h'
    widths = {
        "s": (0xFFFFFFFF, 0x80000000),
        "d": (0xFFFFFFFFFFFFFFFF, 0x8000000000000000),
        "h": (0xFFFF, 0x8000),
    }
    if suffix not in widths:
        print(f"[FSGNJ_SPEC] {inst_name}: unknown width suffix", flush=True)
        return False
    value_mask, sign_mask = widths[suffix]
    fs1 = fs1_bits & value_mask
    fs2 = fs2_bits & value_mask
    if inst_name.startswith("Fsgnj_"):
        expected = (fs2 & sign_mask) | (fs1 & ~sign_mask)
    elif inst_name.startswith("Fsgnjn_"):
        expected = ((~fs2) & sign_mask) | (fs1 & ~sign_mask)
    elif inst_name.startswith("Fsgnjx_"):
        expected = ((fs1 ^ fs2) & sign_mask) | (fs1 & ~sign_mask)
    else:
        print(f"[FSGNJ_SPEC] {inst_name}: not an fsgnj-family op", flush=True)
        return False
    expected &= value_mask
    actual = actual_fd & value_mask
    ok = expected == actual
    print(
        f"[FSGNJ_SPEC] {inst_name} fs1=0x{fs1:016x} fs2=0x{fs2:016x} "
        f"actual=0x{actual:016x} expected=0x{expected:016x} "
        f"{'OK' if ok else 'MISMATCH'}",
        flush=True,
    )
    return ok


# --------------------------------------------------------------------------
# D8 — RISC-V NaN-boxing (FLEN=64) at the FUPool FU layer.
#
# RISC-V unpriv spec §NaN-boxing: a 16-bit half (Zfh) / 32-bit single stored
# in a 64-bit float register is NaN-boxed as 0xffffffffffff_xxxx /
# 0xffffffff_xxxxxxxx. A 16/32-bit value READ from a reg whose box bits are
# not all 1s must return the canonical NaN 0x7e00 / 0x7fc00000 (not the raw
# low bits). This is the register-read side of the invariant whose
# load-result side already lives in lq_core_cl._finalize_load_data.
#
# The width source is the instruction class: in the FPU clusters this model
# assigns (FPU_RR/FPU_RI/FPU_COMPARE/FPU_FMA) the class-name suffix `_s`
# means every float operand is a 32-bit single; `_h` means a 16-bit half;
# `_d`/`_x` mean 64-bit. Fmvp_d_x (the only non-suffixed class in those
# clusters) is a 64-bit op (suffix `_x`) → correctly treated as 64-bit.
# --------------------------------------------------------------------------
def _fp_inst_read_width(inst):
    """FP-register READ width of this FPU op's float source: 16/32/64.

    The trailing class-name token is the float source format in the FPU
    categories this model assigns (FPU_RR/RI/COMPARE/FMA/FLOAT_TO_INT):
    `_s` = 32-bit single, `_h` = 16-bit half (Zfh), anything else = 64-bit.
    The register file stores every single/half NaN-boxed in the 64-bit reg,
    so 16/32-bit reads must unbox (fcvt_s_h reads a half, fcvt_h_s a single:
    the trailing token is the SOURCE format for fcvt too).
    """
    name = type(inst).__name__
    if name.endswith("_s"):
        return 32
    if name.endswith("_h"):
        return 16
    return 64


def _fp_inst_result_width(inst):
    """FP-register write width of this FPU op's float dest: 16/32/64.

    Covers the `_s`/`_h`-suffixed RR/RI/FMA/COMPARE classes plus the
    int→float converters whose class names do NOT carry the dest format:
    fmv.w.x / fmv.h.x and the fcvt.*.* family (fcvt_s_w, fcvt_h_w, ...).
    The dest register class (float vs int) is checked at the call site.

    R2-C: fcvt result width is derived from the DEST format (the token right
    after `fcvt_`), NOT the trailing class suffix — fcvt_d_s has class name
    ending `_s` but produces a 64-bit double, and the old suffix check
    NaN-boxed (clobbered) its 64-bit result. Only an `s` DEST is 32-bit, an
    `h` DEST 16-bit (Zfh plan-set P10).
    """
    mnem = getattr(inst, "mnemonic", "")
    if mnem.startswith("fcvt_"):
        dest_tok = mnem.split("_", 2)[1]
        if dest_tok == "h":
            return 16
        return 32 if dest_tok == "s" else 64
    if mnem == "fmv_w_x":
        return 32
    if mnem == "fmv_h_x":
        return 16
    name = type(inst).__name__
    if name.endswith("_s"):
        return 32
    if name.endswith("_h"):
        return 16
    return 64


def _nan_box_fp_operand(val, width, seq=None):
    """RISC-V NaN-boxing for a 16/32-bit float READ from a 64-bit float reg.

    width=64 → pass the 64-bit value through untouched (64-bit double reads
    are not NaN-box-unboxed at the FLEN=64 boundary).
    width=32 → if the high 32 bits are not the 0xffffffff NaN-box,
    return the canonical qNaN 0x7fc00000; else return the low 32 bits.
    width=16 → if the upper 48 bits are not the 0xffffffffffff NaN-box,
    return the canonical h-NaN 0x7e00 (Spike defaultNaNF16UI); else return
    the low 16 bits.
    """
    if width == 32:
        if (val >> 32) != 0xFFFFFFFF:
            if os.environ.get("BGE_DEBUG"):
                print(
                    f"[NAN_BOX] seq={seq} high32=0x{val >> 32:08x} != 0xffffffff "
                    f"-> canonical qNaN 0x7fc00000",
                    flush=True,
                )
            return 0x7FC00000
        return val & 0xFFFFFFFF
    if width == 16:
        if (val >> 16) != 0xFFFFFFFFFFFF:
            if os.environ.get("BGE_DEBUG"):
                print(
                    f"[NAN_BOX] seq={seq} high48=0x{val >> 16:012x} != "
                    f"0xffffffffffff -> canonical h-NaN 0x7e00",
                    flush=True,
                )
            return 0x7E00
        return val & 0xFFFF
    return val


class FUPoolCL(Component):
    """FUPool CL (Spec: FUPool_Block_Spec.md).

    5 separated clusters with dedicated FUs. All FUs are fully pipelined
    shift-registers. Lazy squash. Completion fires to WriteBack (ADR 0009)
    without internal buffering (ADR 0014).

    Layer 1: getUnit/fu_operand/freeFU CalleeIfcCL methods
    Layer 4: @update_once fires fu_complete + fu_or_lsq_done_idx
    Layer 5: @update_ff shifts pipelines, commits allocations
    """

    def construct(
        s,
        cfg_fu_config_int=P.FU_Int,
        cfg_fu_config_float=P.FU_Float,
        cfg_fu_config_branch=P.FU_Branch,
        cfg_fu_config_vector=P.FU_Vector,
        cfg_fu_config_mem=P.FU_Mem,
        cfg_max_src_regs=P.MaxSrcRegs,
        cfg_max_dest_regs=P.MaxDestRegs,
        cfg_max_op_latency=P.MaxOpLatency,
        cfg_max_threads=P.MaxThreads,
        cfg_num_arch_int_regs=P.NumArchIntRegs,
    ):
        # WS-2: config misa seed for the legalizers below (FUPool
        # applies them at execute, CSRFileCL re-applies at write;
        # both must legalize against the SAME configuration).
        s._cfg_misa_default = misa_seed_for_num_arch_int_regs(
            cfg_num_arch_int_regs
        )
        # -------------------------------------------------------------------
        # Configuration (Spec §7). cfg_* prefix — only assigned in construct.
        # -------------------------------------------------------------------
        # Per-cluster FU configs: list of (name, opClasses, opLatency, pipelined, count)
        s.cfg_fu_config_int = cfg_fu_config_int
        s.cfg_fu_config_float = cfg_fu_config_float
        s.cfg_fu_config_branch = cfg_fu_config_branch
        s.cfg_fu_config_vector = cfg_fu_config_vector
        s.cfg_fu_config_mem = cfg_fu_config_mem

        # Per-cluster NumFUs
        s.cfg_num_fus_int = sum(fu[4] for fu in cfg_fu_config_int)
        s.cfg_num_fus_float = sum(fu[4] for fu in cfg_fu_config_float)
        s.cfg_num_fus_branch = sum(fu[4] for fu in cfg_fu_config_branch)
        s.cfg_num_fus_vector = sum(fu[4] for fu in cfg_fu_config_vector)
        s.cfg_num_fus_mem = sum(fu[4] for fu in cfg_fu_config_mem)

        # Max FU count (for array sizing)
        s.cfg_max_num_fus = max(
            s.cfg_num_fus_int,
            s.cfg_num_fus_float,
            s.cfg_num_fus_branch,
            s.cfg_num_fus_vector,
            s.cfg_num_fus_mem,
            1,
        )

        s.cfg_max_src_regs = cfg_max_src_regs
        s.cfg_max_dest_regs = cfg_max_dest_regs
        s.cfg_max_op_latency = cfg_max_op_latency
        s.cfg_max_threads = cfg_max_threads

        # ADR 0033 §9 Q12 + STA/STD dealloc-at-issue fast path buffer bound.
        # Worst case per cycle: ic_squash iterates ALL in-flight bundles
        # (5 clusters × cfg_max_num_fus × (cfg_max_op_latency + 2) entries
        # across pending_compute + state_complete + state_pipeline) AND
        # fu_operand appends up to IssueWidth=8 entries (squashed non-LDA
        # or STA/STD). BinOp over cfg_ vars + literal — R_FV02 accepts.
        s.cfg_max_fast_path_completes = (
            5 * s.cfg_max_num_fus * (s.cfg_max_op_latency + 2) + 8
        )

        # Per-FU opLatency lookup (flat arrays per cluster, indexed by fu_idx)
        # Built by expanding the FU config (each FU with count=N → N entries)
        def _build_latency_list(fu_config):
            latencies = []
            for fu in fu_config:
                _, _, op_lat, _, count = fu
                for _ in range(count):
                    latencies.append(op_lat)
            return latencies

        s.cfg_fu_latency_int = _build_latency_list(cfg_fu_config_int)
        s.cfg_fu_latency_float = _build_latency_list(cfg_fu_config_float)
        s.cfg_fu_latency_branch = _build_latency_list(cfg_fu_config_branch)
        s.cfg_fu_latency_vector = _build_latency_list(cfg_fu_config_vector)
        s.cfg_fu_latency_mem = _build_latency_list(cfg_fu_config_mem)

        # Per-FU supported opClasses (flat list of lists per cluster)
        def _build_opclass_list(fu_config):
            opclasses = []
            for fu in fu_config:
                _, fu_opclasses, _, _, count = fu
                for _ in range(count):
                    opclasses.append(fu_opclasses)
            return opclasses

        s.cfg_fu_opclasses_int = _build_opclass_list(cfg_fu_config_int)
        s.cfg_fu_opclasses_float = _build_opclass_list(cfg_fu_config_float)
        s.cfg_fu_opclasses_branch = _build_opclass_list(cfg_fu_config_branch)
        s.cfg_fu_opclasses_vector = _build_opclass_list(cfg_fu_config_vector)
        s.cfg_fu_opclasses_mem = _build_opclass_list(cfg_fu_config_mem)

        # Drain state
        s.state_drain_int = 0
        s.state_drain_float = 0
        s.state_drain_branch = 0
        s.state_drain_vector = 0
        s.state_drain_mem = 0

        # -------------------------------------------------------------------
        # Layer 5: state_pipeline_<cluster> — shift-register pipelines.
        # Each FU has cfg_max_op_latency stages. Each stage is a FUCompleteBundle
        # (valid=False means empty stage). Written only by @update_ff.
        #
        # R_FV12: const_func helper for init (no comprehensions in construct).
        # R17: same const_func call in @update_ff reset branch.
        # -------------------------------------------------------------------

        # cl_check: const_func
        def _make_pipeline_stages():
            """Create a fresh pipeline stages array.

            One entry per FU, each entry is a list of MaxOpLatency stages.
            Each stage is a FUCompleteBundle (valid=False = empty).
            R_FV12: const_func — pure (no append, no comprehension).
            R_FV08: uses [None] * N + explicit for-loop assignment.
            """
            result = [None] * s.cfg_max_num_fus
            for fu in range(s.cfg_max_num_fus):
                stages = [None] * s.cfg_max_op_latency
                for stage in range(s.cfg_max_op_latency):
                    stages[stage] = FUCompleteBundle()
                result[fu] = stages
            return result

        # Per-cluster pipeline state (always declared, sized to max_num_fus)
        s.state_pipeline_int = _make_pipeline_stages()
        s.state_pipeline_float = _make_pipeline_stages()
        s.state_pipeline_branch = _make_pipeline_stages()
        s.state_pipeline_vector = _make_pipeline_stages()
        s.state_pipeline_mem = _make_pipeline_stages()

        # Per-cluster in-flight count (for getUnit free check)
        # in_flight[fu] = number of valid stages in pipeline[fu]
        # cl_check: const_func
        def _make_in_flight_counts():
            """Create in-flight count array (all zeros)."""
            return [0] * s.cfg_max_num_fus

        s.state_in_flight_int = _make_in_flight_counts()
        s.state_in_flight_float = _make_in_flight_counts()
        s.state_in_flight_branch = _make_in_flight_counts()
        s.state_in_flight_vector = _make_in_flight_counts()
        s.state_in_flight_mem = _make_in_flight_counts()

        # Round-robin allocation pointer (per cluster)
        s.state_rr_ptr_int = 0
        s.state_rr_ptr_float = 0
        s.state_rr_ptr_branch = 0
        s.state_rr_ptr_vector = 0
        s.state_rr_ptr_mem = 0

        # -------------------------------------------------------------------
        # Layer 1: pending_compute_<cluster> — compute results waiting to
        # enter the pipeline. Set by fu_operand CalleeIfcCL, consumed by
        # @update_ff (shifts into pipeline stage[0]).
        # -------------------------------------------------------------------
        # cl_check: const_func
        def _make_pending_compute():
            """Create pending compute array (all empty).

            R_FV12: const_func — pure (no comprehension).
            R_FV08: uses [None] * N + explicit for-loop assignment.
            """
            result = [None] * s.cfg_max_num_fus
            for fu in range(s.cfg_max_num_fus):
                result[fu] = FUCompleteBundle()
            return result

        s.pending_compute_int = _make_pending_compute()
        s.pending_compute_float = _make_pending_compute()
        s.pending_compute_branch = _make_pending_compute()
        s.pending_compute_vector = _make_pending_compute()
        s.pending_compute_mem = _make_pending_compute()

        # -------------------------------------------------------------------
        # Layer 4: state_complete_<cluster> — completions waiting to fire
        # fu_complete. Set by @update_ff (when tail stage shifts out),
        # cleared by @update_ff (deferred from @update_once via
        # pending_complete_fired_* flags — R15 fix).
        # -------------------------------------------------------------------
        s.state_complete_int = _make_pending_compute()
        s.state_complete_float = _make_pending_compute()
        s.state_complete_branch = _make_pending_compute()
        s.state_complete_vector = _make_pending_compute()
        s.state_complete_mem = _make_pending_compute()

        # R15: pending_complete_fired_* — set by @update_once (fire),
        # consumed by @update_ff (clear state_complete slot). pending_
        # prefix = not subject to R15.
        # cl_check: const_func
        def _make_fired_flags():
            return [False] * s.cfg_max_num_fus

        s.pending_complete_fired_int = _make_fired_flags()
        s.pending_complete_fired_float = _make_fired_flags()
        s.pending_complete_fired_branch = _make_fired_flags()
        s.pending_complete_fired_vector = _make_fired_flags()
        s.pending_complete_fired_mem = _make_fired_flags()

        # R32: local helper for empty FUCompleteBundle (avoids external
        # constructor call in @update_ff).
        def _make_empty_bundle():
            return FUCompleteBundle()

        # -------------------------------------------------------------------
        # Layer 1: CalleeIfcCL methods — getUnit, fu_operand, freeFU
        # -------------------------------------------------------------------

        # Helper: check if FU supports an opClass
        def _fu_supports(cluster_opclasses, fu_idx, op_class):
            return op_class in cluster_opclasses[fu_idx]

        # Helper: find a free FU in a cluster (in_flight < pipeline_depth)
        def _find_free_fu(
            cluster_pipeline,
            cluster_in_flight,
            cluster_opclasses,
            cluster_latencies,
            rr_ptr,
            op_class,
        ):
            """Find a free FU that supports op_class. Returns (fu_idx, found)."""
            num_fus = len(cluster_opclasses)
            for offset in range(num_fus):
                fu = (rr_ptr + offset) % num_fus
                if not _fu_supports(cluster_opclasses, fu, op_class):
                    continue
                # Free if in_flight < pipeline_depth (= op_latency)
                if cluster_in_flight[fu] < cluster_latencies[fu]:
                    return fu, True
            return 0, False

        # --- getUnit per-cluster (combinational CalleeIfcCL) ---
        # Returns FUAllocResp with fu_idx or no_capable/busy.
        # Accesses s.state_in_flight_<cluster> and s.state_rr_ptr_<cluster>
        # directly (not via closure) because @update_ff reset replaces them.

        def _make_getunit_method(
            cluster_name, cluster_opclasses, cluster_latencies
        ):
            def method(op_class):
                # Get per-cluster state directly from s (avoids stale closure)
                if cluster_name == Cluster.INT:
                    in_flight = s.state_in_flight_int
                    rr_ptr = s.state_rr_ptr_int
                elif cluster_name == Cluster.FLOAT:
                    in_flight = s.state_in_flight_float
                    rr_ptr = s.state_rr_ptr_float
                elif cluster_name == Cluster.BRANCH:
                    in_flight = s.state_in_flight_branch
                    rr_ptr = s.state_rr_ptr_branch
                elif cluster_name == Cluster.VECTOR:
                    in_flight = s.state_in_flight_vector
                    rr_ptr = s.state_rr_ptr_vector
                elif cluster_name == Cluster.MEM:
                    in_flight = s.state_in_flight_mem
                    rr_ptr = s.state_rr_ptr_mem
                else:
                    return FUAllocResp(valid=True, no_capable=True)

                # Check if any FU supports this opClass
                has_capable = False
                for fu in range(len(cluster_opclasses)):
                    if _fu_supports(cluster_opclasses, fu, op_class):
                        has_capable = True
                        break
                if not has_capable:
                    return FUAllocResp(valid=True, no_capable=True)

                # Find a free FU (in_flight < pipeline_depth = op_latency)
                num_fus = len(cluster_opclasses)
                for offset in range(num_fus):
                    fu = (rr_ptr + offset) % num_fus
                    if not _fu_supports(cluster_opclasses, fu, op_class):
                        continue
                    if in_flight[fu] < cluster_latencies[fu]:
                        op_lat = cluster_latencies[fu]
                        return FUAllocResp(
                            valid=True,
                            fu_idx=fu,
                            op_latency=op_lat,
                            actual_latency=op_lat,
                            pipelined=True,
                        )
                return FUAllocResp(valid=True, busy=True)

            return method

        def _getunit_rdy():
            return True

        # Create getUnit CalleeIfcCL per cluster
        s.getUnit_int = CalleeIfcCL(
            method=_make_getunit_method(
                Cluster.INT,
                s.cfg_fu_opclasses_int,
                s.cfg_fu_latency_int,
            ),
            rdy=_getunit_rdy,
        )
        s.getUnit_float = CalleeIfcCL(
            method=_make_getunit_method(
                Cluster.FLOAT,
                s.cfg_fu_opclasses_float,
                s.cfg_fu_latency_float,
            ),
            rdy=_getunit_rdy,
        )
        s.getUnit_branch = CalleeIfcCL(
            method=_make_getunit_method(
                Cluster.BRANCH,
                s.cfg_fu_opclasses_branch,
                s.cfg_fu_latency_branch,
            ),
            rdy=_getunit_rdy,
        )
        s.getUnit_vector = CalleeIfcCL(
            method=_make_getunit_method(
                Cluster.VECTOR,
                s.cfg_fu_opclasses_vector,
                s.cfg_fu_latency_vector,
            ),
            rdy=_getunit_rdy,
        )
        s.getUnit_mem = CalleeIfcCL(
            method=_make_getunit_method(
                Cluster.MEM,
                s.cfg_fu_opclasses_mem,
                s.cfg_fu_latency_mem,
            ),
            rdy=_getunit_rdy,
        )

        # --- fu_operand per-cluster (CalleeIfcCL: latches compute request) ---
        # Calls inst.compute(operands) + extract_results(), stores result
        # in pending_compute[fu_idx].

        # Import extract_results at module level (grilling decision: direct import)
        try:
            from pyisa.riscv.phase_executor import (
                extract_results as _extract_results,
            )
        except ImportError:
            # Fallback for test environment without pyisa
            _extract_results = None

        def _make_fu_operand_method(cluster_name):
            def method(req):
                """Process a fu_operand request (Spec §3.2).

                Calls inst.compute(operands) + extract_results(), stores
                result in pending_compute[fu_idx]. If squashed, skips compute.

                Accesses s.pending_compute_<cluster> directly (not via closure)
                because @update_ff reset replaces the list — closure would
                point to the stale list.
                """
                # DEBUG: trace at method entry (before valid check)
                import os as _os

                if _os.environ.get("BGE_DEBUG"):
                    _v = req.valid
                    _sq = getattr(req, "squashed", "?")
                    _pc = getattr(req.inst, "pc", 0) if req.inst else 0
                    _sn = getattr(req, "seqnum", -1)
                    print(
                        f"[FU_ENTRY] seq={_sn} pc=0x{_pc:x} cluster={cluster_name} "
                        f"valid={_v} squash={_sq}",
                        flush=True,
                    )
                if not req.valid:
                    return
                fu_idx = req.fu_idx
                # DEBUG: trace all fu_operand calls that pass valid check
                if _os.environ.get("BGE_DEBUG"):
                    _cat = (
                        getattr(req.inst, "category", "?") if req.inst else "?"
                    )
                    _opc = (
                        getattr(req.inst, "op_class", "?") if req.inst else "?"
                    )
                    print(
                        f"[FU_DBG] seq={_sn} pc=0x{_pc:x} cluster={cluster_name} "
                        f"cat={_cat} opc={_opc} squash={_sq}",
                        flush=True,
                    )
                # Access pending_compute directly from s to avoid stale closure
                if cluster_name == Cluster.INT:
                    bundle = s.pending_compute_int[fu_idx]
                elif cluster_name == Cluster.FLOAT:
                    bundle = s.pending_compute_float[fu_idx]
                elif cluster_name == Cluster.BRANCH:
                    bundle = s.pending_compute_branch[fu_idx]
                elif cluster_name == Cluster.VECTOR:
                    bundle = s.pending_compute_vector[fu_idx]
                elif cluster_name == Cluster.MEM:
                    bundle = s.pending_compute_mem[fu_idx]
                else:
                    return

                # Unconditionally clear stale branch metadata so all code paths
                # (normal compute, squashed bypass, no extractor, no compute
                # method) start from clean branch metadata.  Existing branch-
                # specific logic below overwrites these for actual branches.
                bundle.branch_mispredict = False
                bundle.actual_target = 0
                bundle.branch_taken = False
                # F1 (grill Q2): clear stale fault_info alongside the branch
                # metadata — pending_compute bundles are REUSED via swap, so
                # a tval stamped by a previous occupant must never leak into
                # this use (the stamp below is per-detection).
                if bundle.fault_info is not None:
                    bundle.fault_info.fault_valid = False
                    bundle.fault_info.fault_code = 0
                    bundle.fault_info.fault_addr = 0
                    bundle.fault_info.fault_addr2 = 0
                    bundle.fault_info.fault_inst = 0

                if req.squashed:
                    # Squashed bypass: skip compute, set squashed=True
                    bundle.valid = True
                    bundle.seqnum = req.seqnum
                    # P1: carry the ROB slot identity on the completion.
                    bundle.rob_idx = req.rob_idx
                    bundle.alloc_no = req.alloc_no
                    bundle.sre_id = getattr(req, "sre_id", -1)
                    bundle.tid = getattr(req.inst, "tid", 0) if req.inst else 0
                    bundle.squashed = True
                    bundle.dest_count = 0
                    bundle.wbinfo = req.wbinfo
                    # ADR 0030: copy mem uop routing info for LSQ firing
                    bundle.uop_type = req.uop_type
                    bundle.lq_idx = req.lq_idx
                    bundle.sq_idx = req.sq_idx
                    # ADR 0033 §9 Q12: squashed fast path -
                    # pending_fast_path_completes buffers (cluster_id,
                    # iq_local_id) for up_fire_completions to fire
                    # fu_real_complete at issue cycle.
                    # P3 (plan-set 2026-09-05 round 4): LDA is INCLUDED in
                    # the Q12 fast path (drain invariant: an IQ slot may be
                    # freed only by a fu_real_complete for an ISSUED entry;
                    # a squashed LDA NOP-issues here dependency-ordered, so
                    # firing at issue is legal — closes trigger #9). The
                    # squashed LDA bundle NEVER calls fu_complete_lsq_load
                    # (up_fire_completions gates the LDA branch on
                    # `not bundle.squashed`): no LSQ/LQ/mem-pipeline
                    # interaction (squashed reqs never computed eff-addr).
                    # Fix B: STA/STD are deallocated at issue (@update_ff
                    # section 1), so fu_real_complete is always a no-op for
                    # them. If the IQ slot is reused before the stale
                    # fu_real_complete fires (1-2 cycles later), the new
                    # entry would be incorrectly deallocated. Exclude STA/STD.
                    if req.uop_type not in (
                        MemUopType.STA,
                        MemUopType.STD,
                        MemUopType.AMO,
                        MemUopType.SC,
                    ):
                        # R24 fix: pre-allocated fixed-size buffer + count.
                        s.pending_fast_path_completes[
                            s.pending_fast_path_completes_count
                        ] = (req.wbinfo.cluster_id, req.wbinfo.iq_local_id)
                        s.pending_fast_path_completes_count += 1
                        if os.environ.get("BGE_DEBUG"):
                            print(
                                "[FU_FP_COMPLETE] cluster=",
                                req.wbinfo.cluster_id,
                                "iq_local=",
                                req.wbinfo.iq_local_id,
                                "seq=",
                                req.seqnum,
                                flush=True,
                            )
                    return

                # Normal path: call inst.compute(operands) + extract_results
                # D4: _build_operands handles all ~18 non-Mem categories
                # D3: compute() may raise IllegalInstFault (reserved encodings)
                # — caught below and converted to a fault-flags result
                if req.inst is not None and hasattr(req.inst, "compute"):
                    operands = _build_operands(req.inst, req.operands_data)
                    # Plan-set Problem 3 (mi-illegal): some reserved encodings
                    # (e.g. the all-zeros c.unimp pattern at bad2/bad5/bad8,
                    # which decodes to C_addi4spn) raise IllegalInstFault from
                    # compute() as a Python exception. The model's illegal-trap
                    # convention is fault-flags-on-result (FUPool §2.4 / ADR
                    # 0012 + pyisa ADR 0002), so convert the exception into a
                    # duck-typed fault result and fall through to the existing
                    # FS=off / CSR-legality blocks and extract_results unchanged.
                    # The fault then propagates FUPool → WriteBack wb_fault →
                    # ROB FaultInfo(2) → Commit trap (mcause=2, mepc = illegal
                    # inst's PC, redirect to mtvec); the trap squash retires
                    # younger insts (incl. the phantom 2-byte 0x0000 the
                    # frontend also fetched).
                    try:
                        result = req.inst.compute(operands)
                    except IllegalInstFault as _iif:
                        # Duck-typed fault result: every attr the per-category
                        # extractors read directly (no getattr fallback):
                        # result_0/result_1 (ALU/CSR/ZCMP), new_npc/branch_taken
                        # (BRANCH/JUMP/SYSTEM_PRIV), new_csr_val (CSR),
                        # trap_detect/trap_cause (SYSTEM_PRIV), eff_addr/flags.
                        result = SimpleNamespace(
                            fault_detect=True,
                            fault_type=RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION,
                            result_0=0,
                            result_1=0,
                            eff_addr=0,
                            new_npc=0,
                            branch_taken=False,
                            new_csr_val=0,
                            trap_detect=False,
                            trap_type=0,
                            trap_cause=0,
                            flags=0,
                        )

                    # BGE_DEBUG: fsgnj-family spec check (RISC-V §8.4).
                    if os.environ.get("BGE_DEBUG"):
                        _fsgnj_name = type(req.inst).__name__
                        if _fsgnj_name.startswith("Fsgnj"):
                            _fsgnj_spec_check(
                                _fsgnj_name,
                                getattr(operands, "src_val_0", 0),
                                getattr(operands, "src_val_1", 0),
                                getattr(result, "result_0", 0),
                            )

                    # mstatus.FS=off illegal-instruction trap (plan-set
                    # 2026-08-12 FS-trap gap, FUPool §2.4 extension): RISC-V
                    # unpriv §8.1 requires ANY floating-point instruction
                    # (load/store/FPU_*) to raise an illegal-instruction trap
                    # when mstatus.FS == OFF. ReadOperandBaseCL captured
                    # inst.mstatus_fs = (mstatus >> 13) & 0x3 at Execute time
                    # (ONLY for IsFloating ops — non-FP instructions never
                    # carry the attribute, so the getattr default never fires
                    # for them). Mirror the CSR-legality block below. Stores
                    # are commit-time (LSQ commit_stores), so memory is
                    # untouched; the existing fault propagation (bundle.
                    # fault_detect -> WB wb_fault -> ROB FaultInfo(2) ->
                    # Commit mtvec mcause=2) handles the trap. Apply only when
                    # compute returned a result carrying fault fields.
                    # F3 (plan-set 2026-11-18 P4, grill Q4): the check ALSO
                    # covers fcsr/fflags/frm CSR accesses (0x001/0x002/
                    # 0x003) with FS=Off — Spike verify_permissions/
                    # require_fp parity, reads AND writes.  ReadOperandBaseCL
                    # stamps the same inst.mstatus_fs for CSR-category ops
                    # (read_operand_base_cl CSR block), so the stamp is
                    # reused unchanged.  fsw/fsd keep their existing
                    # IsFloating behavior.
                    _fs_cat = getattr(req.inst, "category", None)
                    _fp_csr_access = (
                        _fs_cat == "CSR"
                        or (_fs_cat and _fs_cat.startswith("CSR_"))
                    ) and (
                        getattr(req.inst, "csr_num", 0)
                        or getattr(result, "csr_num", 0)
                    ) in (FP_FFLAGS, FP_FRM, FP_FCSR)
                    if (
                        (
                            getattr(req.inst, "IsFloating", False)
                            or _fp_csr_access
                        )
                        and hasattr(result, "fault_detect")
                        and hasattr(result, "fault_type")
                        and getattr(req.inst, "mstatus_fs", 0) == FPUStatus.OFF
                    ):
                        result.fault_detect = True
                        result.fault_type = (
                            RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION
                        )

                    # CSR legality check (FUPool §2.4 / Commit §3.6): use
                    # pyisa's existing validate_csr_access mechanism instead
                    # of a parallel whitelist (Trap #5: don't add a parallel
                    # mechanism when an existing one already works).
                    # is_write = inst.csr_write_valid, set by compute() with
                    # the exact funct3/rs1 semantics: Csrrw/Csrrwi always
                    # write (True); Csrrs/Csrrc write only when RS1 != 0;
                    # Csrrsi/Csrrci write only when CSRIMM != 0. This makes
                    # validate_csr_access_for_prv apply its read-only check
                    # (0xC00-0xC1F counters, ID regs) exactly for true write
                    # accesses — csrrw a0, cycle, x0 traps, while a pure read
                    # (e.g. csrrs x0, cycle, x0) does not. inst.csr_num is set
                    # by compute() (isa_header.py: self.csr_num =
                    # bits(machInst, 31, 20)). inst.priv_mode is set by
                    # ReadOperandBaseCL for CSR category.
                    category = getattr(req.inst, "category", None)
                    if category == "CSR" or (
                        category and category.startswith("CSR_")
                    ):
                        _csr_num = getattr(req.inst, "csr_num", 0) or getattr(
                            result, "csr_num", 0
                        )
                        _priv = getattr(req.inst, "priv_mode", RiscvISA.PRV_M)
                        _ok, _err, _min_priv = (
                            RiscvISA.validate_csr_access_for_prv(
                                _csr_num,
                                is_write=getattr(
                                    req.inst, "csr_write_valid", False
                                ),
                                current_prv=_priv,
                                rv_type=RiscvISA.RV64,
                            )
                        )
                        if not _ok:
                            result.fault_detect = True
                            result.fault_type = (
                                RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION
                            )

                    # Plan-set 2026-08-21 bad5: MSTATUS.TVM conditional
                    # illegal-instruction trap (RISC-V priv §3.1.6.1, §4.2.1).
                    # In S-mode (PRV_S=1) with MSTATUS.TVM=1:
                    #   - sfence.vma (SYSTEM_PRIV, mnemonic 'sfence_vma')
                    #     raises illegal-instruction (mcause=2).
                    #   - satp (CSR 0x180) read/write raises illegal-instruction.
                    # M-mode is never gated; TVM=0 S-mode is never gated.
                    # ReadOperandBaseCL captured inst.mstatus_tvm at Execute
                    # time (getattr default 0 = not gated for insts that did
                    # not carry the attribute). TVM trap takes precedence over
                    # the normal sfence.vma no-op / satp access path
                    # (fault_detect=True suppresses the normal path).
                    _priv_tvm = getattr(req.inst, "priv_mode", RiscvISA.PRV_M)
                    _tvm = getattr(req.inst, "mstatus_tvm", 0)
                    if _priv_tvm == RiscvISA.PRV_S and _tvm == 1:
                        if (
                            category == "SYSTEM_PRIV"
                            and getattr(req.inst, "mnemonic", "")
                            == "sfence_vma"
                        ):
                            result.fault_detect = True
                            result.fault_type = (
                                RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION
                            )
                        elif category == "CSR" or (
                            category and category.startswith("CSR_")
                        ):
                            _tvm_csr_num = getattr(
                                req.inst, "csr_num", 0
                            ) or getattr(result, "csr_num", 0)
                            if _tvm_csr_num == 0x180:  # satp
                                result.fault_detect = True
                                result.fault_type = (
                                    RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION
                                )

                    # =========================================================
                    # ADR 0040: CSR SFU — trap/return state update.
                    # The dedicated CSR SFU owns the architectural
                    # trap/return update (priv + mstatus + trap CSRs) for
                    # SYSTEM_PRIV instructions, mirroring pyisa
                    # runtime.py do_mret/do_sret (lines 1671-1741) EXACTLY:
                    #   - SRET (trap_type==4): SPP bit 8 → priv; mstatus
                    #     SIE=SPIE, SPIE=1, SPP=0, MPRV clear if leaving S.
                    #   - MRET (trap_type==3) / MNRET (trap_type==7): MPP
                    #     bits 12:11 → priv; MIE=MPIE, MPIE=1, MPP=U(0),
                    #     MPRV clear if leaving M.
                    #   - Exceptions/faults (fault_detect + fault_code>0,
                    #     incl. ECALL/EBREAK/WFI): enter M-mode —
                    #     mcause=fault_code, mepc=pc, mtval=fault_addr,
                    #     mstatus MPP=current_prv, MPIE=old MIE, MIE=0.
                    # The fault_detect/fault_type flow to the bundle (and
                    # hence Commit's trap redirect) is UNCHANGED — Commit
                    # still performs the squash + redirect. This block ONLY
                    # applies the state update; it must NOT double-apply for
                    # normal instructions (no trap_write for benign system
                    # ops like sfence.vma / fence).
                    # =========================================================
                    # ADR 0040 gate: the CSR SFU's trap/return state update
                    # fires for ANY trap/return instruction — NOT only
                    # SYSTEM_PRIV-with-fault_detect. The raw compute result
                    # flags traps in two ways:
                    #   - fault_detect=True (ecall/ebreak/wfi, IllegalInstFault
                    #     conversions, operand-dependent faults)
                    #   - trap_detect=True (mret/sret/mnret set ONLY
                    #     trap_detect + trap_type, NOT fault_detect — the
                    #     previous SYSTEM_PRIV-and-fault_detect gate silently
                    #     skipped return-from-trap, so priv/mstatus were never
                    #     updated on MRET/SRET: the rv64mi-p-illegal mret
                    #     never restored MPP/MPIE).
                    # Illegal/fault results of ANY category (e.g. the c.unimp
                    # all-zeros pattern that decodes to C_addi4spn and raises
                    # IllegalInstFault from compute) must also update mcause/
                    # mepc/mstatus (ADR 0040 §4 — the core owns the trap state
                    # update for every executed-instruction fault).
                    _any_trap = getattr(
                        result, "fault_detect", False
                    ) or getattr(result, "trap_detect", False)
                    # ADR 0040 §4 (FINAL DESIGN, user-grilled 2026-08-21):
                    # Mechanism 1 + Mechanism 2 — the FUPool COMPUTES the
                    # per-CSR update dict for ANY trap/return instruction
                    # (SFU-routed mret/sret/mnret/ecall/wfi/CSR_* AND any
                    # faulted instruction of ANY category — e.g. a
                    # speculative c.unimp decoding to C_addi4spn that raises
                    # IllegalInstFault) but NEVER writes CSR state at
                    # execute. The dict is carried in bundle.trap_updates →
                    # WB → ROB → ROB head; Commit applies it via
                    # csr_file.trap_write only when the instruction reaches
                    # the ROB head. A wrong-path faulted instruction is
                    # squashed before commit → its dict never applies (the
                    # old execute-time s.trap_write poisoned mepc/mstatus for
                    # speculative faults — the rv64mi-p-illegal exit=5 bug).
                    if _any_trap:
                        _trap_type = getattr(result, "trap_type", 0)
                        _trap_fc = getattr(result, "fault_type", 0) or getattr(
                            result, "trap_cause", 0
                        )
                        _is_ret = _trap_type in (3, 4, 7) and _trap_fc == 0
                        if _is_ret:
                            # --- Return-from-trap (mret/sret/mnret) ---
                            # inst.mstatus_pre/mtvec_pre/medeleg_pre were
                            # pre-read by ReadOperandBaseCL at Execute time
                            # (same cycle as inst.priv_mode) — the FUPool
                            # reads THIS snapshot, never the (possibly
                            # updated) commit-time CSRFile state.
                            _mst = getattr(req.inst, "mstatus_pre", None)
                            if _mst is None:
                                _mst = 0
                            _mst &= 0xFFFFFFFFFFFFFFFF
                            if _trap_type == 4:
                                # SRET: mirror pyisa do_sret lines 1730-1738.
                                _spp = (_mst >> 8) & 0x1
                                _new_prv = (
                                    RiscvISA.PRV_S if _spp else RiscvISA.PRV_U
                                )
                                _spie = (_mst >> 5) & 0x1
                                _new_mst = (_mst & ~(1 << 1)) | (_spie << 1)
                                _new_mst |= 1 << 5
                                _new_mst &= ~(1 << 8)
                                if _new_prv != RiscvISA.PRV_M:
                                    _new_mst &= ~(1 << 17)
                                # P1 (plan-set 2026-11-17, grill G3): the
                                # CSR-SFU trap/return dict carries the same
                                # storage-resident mstatus legalization as
                                # the CSRFile write paths (re-applied
                                # idempotently at the trap_write landing).
                                _new_mst = legalize_mstatus_storage(
                                    _mst, _new_mst, s._cfg_misa_default
                                )
                                bundle.trap_updates = {
                                    MISCREG_PRV_KEY: _new_prv,
                                    0x300: _new_mst,
                                }
                            else:
                                # MRET (3) / MNRET (7): mirror pyisa do_mret
                                # lines 1691-1700. The model has NO Smrnmi
                                # mnstatus/mnepc CSRs (0x744/0x745 read 0 and
                                # are illegal-writes) — MNRET is treated as
                                # MRET (NMI uses mepc, riscv_isa.py comment).
                                _mpp = (_mst >> 11) & 0x3
                                _mpie = (_mst >> 7) & 0x1
                                _new_mst = (_mst & ~(1 << 3)) | (_mpie << 3)
                                _new_mst |= 1 << 7
                                _new_mst &= ~(0x3 << 11)
                                _new_mst |= RiscvISA.PRV_U << 11
                                if _mpp != RiscvISA.PRV_M:
                                    _new_mst &= ~(1 << 17)
                                # P1 (plan-set 2026-11-17, grill G3): same
                                # storage-resident legalization as the SRET
                                # site above (identical at all four P1 sites).
                                _new_mst = legalize_mstatus_storage(
                                    _mst, _new_mst, s._cfg_misa_default
                                )
                                bundle.trap_updates = {
                                    MISCREG_PRV_KEY: _mpp,
                                    0x300: _new_mst,
                                }
                        else:
                            # --- Exception / fault ---
                            # Plan-set 2026-08-24 (head-time trap generator):
                            # the per-CSR exception/fault update dict is NO
                            # LONGER computed here at Execute time. It moved
                            # to Commit's head-time generator
                            # (commit_cl._build_head_trap_dict), which builds
                            # the dict at the ROB-head fault-taken point from
                            # the recorded FaultInfo + fault PC + committed
                            # CSR state (via the Commit→CSRFile csr_read
                            # port) — mirroring the exact M-mode dict +
                            # medeleg→S-mode delegation math this block used
                            # to hold. The FaultInfo itself (fault_code/
                            # fault_addr/fault_addr2/fault_inst) still flows
                            # via bundle.fault_detect/fault_type → WB
                            # wb_rob_update_fault → the ROB's shared
                            # oldest-non-squashed fault slot, so the head
                            # generator has everything it needs. No
                            # bundle.trap_updates is produced for exceptions
                            # (returns still carry their Mechanism-1 dict
                            # above).
                            pass

                    # Extract results
                    if _extract_results is not None:
                        extracted = _extract_results(category, result)
                        # M4 (plan-set 2026-09-02 Problem B, RESIDUAL #3 round-4,
                        # grill-authorized 2026-09-04): PC-representation
                        # invariant — normalize the resolved branch redirect
                        # target (Result.new_npc) to UNSIGNED 64-bit where it
                        # ENTERS the CL pipeline. pyisa's generated compute()
                        # sign-flips high-VA (bit-63 set) NPCs via rvSext (Sv39
                        # S-mode handlers at 0xffffffffffe...); unmasked, the
                        # negative Python int flows bundle.actual_target → WB →
                        # IEW ic_next_pc → commit bc_commit_pc → BAC and poisons
                        # bacPC, while BTB entries are installed under positive
                        # tags — BTBCL._tag(pc)=(pc>>1)>>10 carries the sign, so
                        # every negative probe misses (beq predict coverage
                        # 0.4%). The spec ALREADY declares this field unsigned
                        # (FUPool_Block_Spec §2.5 completionActualTarget:
                        # unsigned<PCWidth>); this mask restores the documented
                        # representation at its producing boundary. One site
                        # covers the mispredict redirect AND the mret/sepc
                        # fault_addr consumer (WB forwards the same bundle
                        # field). Fix #1's compare mask below is now an identity
                        # but stays as defense for pred_target's sign.
                        if extracted is not None:
                            extracted.actual_target = (
                                extracted.actual_target & ((1 << 64) - 1)
                            )
                    else:
                        extracted = None

                    # Plan-set 2026-08-13 mi-mafetch SECONDARY: IALIGN=32
                    # MRET mepc[1] mask. When misa.C == 0 (RVC disabled,
                    # IALIGN=32), an MRET to a 2-mod-4 mepc must mask mepc[1]
                    # (RISC-V priv §3.1.6.4). ReadOperandBaseCL captured
                    # inst.misa_c at Execute time (getattr default 1 = C set,
                    # no mask). SRET (trap_type != 3) does NOT mask sepc.
                    if (
                        extracted is not None
                        and getattr(result, "trap_type", 0) == 3  # MRET
                        and getattr(req.inst, "misa_c", 1) == 0
                    ):
                        extracted.actual_target = (
                            extracted.actual_target & ~0x2
                        )

                    # Plan-set 2026-08-13 mi-mafetch GRILL DECISION 3:
                    # instruction-address-misaligned fault on a branch/jump
                    # target. When a control-flow instruction resolves to a
                    # 2-mod-4 target while misa.C == 0 (IALIGN=32), the fetch
                    # of that target is misaligned → trap (mcause=0
                    # CAUSE_MISALIGNED_FETCH, mepc = branch PC, mtval = the
                    # misaligned target). ReadOperandBaseCL captured
                    # inst.misa_c for IsControl ops (getattr default 1).
                    # Spike gold trace (rv64mi-p-ma_fetch): epc=0x80000270,
                    # tval=0x80000276. fault_type is the non-zero sentinel
                    # FAULT_TYPE_MISALIGNED_FETCH so it routes as an exception
                    # (fault_code==0 ⇔ return-from-trap collision resolved);
                    # the cpu_trap handler maps it back to mcause=0.
                    if (
                        extracted is not None
                        and (extracted.branch_taken or extracted.actual_target)
                        and getattr(req.inst, "misa_c", 1) == 0
                        and (extracted.actual_target & 0x3) == 0x2
                    ):
                        extracted.fault_detect = True
                        extracted.fault_type = (
                            RiscvISA.FAULT_TYPE_MISALIGNED_FETCH
                        )
                        # actual_target stays = the misaligned target so WB
                        # puts it in FaultInfo.fault_addr → Commit mtval.
                        # (bundle.actual_target is consumed by WriteBack for
                        # both the mispredict redirect and the fault_addr.)

                    # DEBUG: trace ALL instructions in the addi loop body range
                    import os as _os

                    _pc_val = getattr(req.inst, "pc", 0)
                    if _os.environ.get("BGE_DEBUG"):
                        _npc_val = getattr(req.inst, "npc", "MISSING")
                        _pt = getattr(req.inst, "pred_target", 0)
                        _bt = extracted.branch_taken if extracted else None
                        _at = extracted.actual_target if extracted else None
                        _od = (
                            req.operoperands_data
                            if hasattr(req, "operoperands_data")
                            else req.operands_data
                        )
                        _s0 = _od[0] if len(_od) > 0 else 0
                        _s1 = _od[1] if len(_od) > 1 else 0
                        _rd = (
                            extracted.dest_vals[0]
                            if (extracted and len(extracted.dest_vals) > 0)
                            else None
                        )
                        print(
                            f"[EXE_DBG] seq={req.seqnum} pc=0x{_pc_val:x} "
                            f"cls={type(req.inst).__name__} "
                            f"rd={_rd} "
                            f"bt={_bt} at=0x{_at if _at else 0:x} "
                            f"pred=0x{_pt:x} "
                            f"squash={req.squashed} "
                            f"src0=0x{_s0 & 0xFFFFFFFFFFFFFFFF:x} "
                            f"src1=0x{_s1 & 0xFFFFFFFFFFFFFFFF:x}",
                            flush=True,
                        )

                    # Populate bundle
                    bundle.valid = True
                    bundle.seqnum = req.seqnum
                    # P1: carry the ROB slot identity on the completion.
                    bundle.rob_idx = req.rob_idx
                    bundle.alloc_no = req.alloc_no
                    bundle.sre_id = getattr(req, "sre_id", -1)
                    bundle.tid = getattr(req.inst, "tid", 0)
                    bundle.squashed = False
                    bundle.dest_count = req.dest_count
                    bundle.wbinfo = req.wbinfo
                    # ADR 0030: copy mem uop routing info for LSQ firing
                    bundle.uop_type = req.uop_type
                    bundle.lq_idx = req.lq_idx
                    bundle.sq_idx = req.sq_idx

                    if extracted is not None:
                        # D8 (write side, width-generalized — Zfh plan-set
                        # P10): a 16-bit half / 32-bit single RESULT written
                        # to a float reg must be NaN-boxed (half: high 48 =
                        # 0xffffffffffff; single: high 32 = 0xffffffff) so
                        # the register file stays consistent with the
                        # read-side NaN-box check (_nan_box_fp_operand) and
                        # the load-side boxing
                        # (lq_core_cl._finalize_load_data). feq.s etc.
                        # write INT dests — the flat-index class check below
                        # skips them. Gate to FPU categories (some VEC classes
                        # also end in `_s`/`_h` but have their own result
                        # encoding).
                        _result_width = (
                            _fp_inst_result_width(req.inst)
                            if getattr(req.inst, "category", "").startswith(
                                "FPU"
                            )
                            else 0
                        )
                        # Copy dest_vals
                        for d in range(
                            min(
                                len(extracted.dest_vals),
                                len(bundle.result_data),
                            )
                        ):
                            bundle.result_data[d].valid = d < req.dest_count
                            _rd_val = extracted.dest_vals[d]
                            if _result_width in (16, 32):
                                _flat = bundle.wbinfo.dest_phys_reg[d]
                                if (
                                    P.FlatIndexBase_Float
                                    <= _flat
                                    < P.FlatIndexBase_Vec
                                ):
                                    if _result_width == 16:
                                        _rd_val |= 0xFFFFFFFFFFFF0000
                                    else:
                                        _rd_val |= 0xFFFFFFFF00000000
                            bundle.result_data[d].data = _rd_val
                        bundle.eff_addr = extracted.eff_addr
                        bundle.fault_detect = extracted.fault_detect
                        bundle.fault_type = extracted.fault_type
                        bundle.branch_taken = extracted.branch_taken
                        bundle.actual_target = extracted.actual_target
                        # ADR-0048 P2.2: the resolve event's ground truth. Set
                        # from the OP CLASS, not from `branch_taken`/
                        # `actual_target`: a conditional resolving not-taken
                        # carries a zero target and would otherwise be read as a
                        # non-branch and silently skip its training.
                        bundle.is_branch = getattr(
                            req.inst, "op_class", ""
                        ) in (
                            P.OpClass_CondBranch,
                            P.OpClass_DirectBranch,
                        )
                        # D9 (2026-08-10): the fflags dest is populated HERE
                        # at the FUPool — the OR-accrual moved from WriteBack
                        # (the old D3 bundle.fp_flags → WB _fp_flags_or path
                        # is removed). The fflags dest is located by its
                        # REG_CLASS_FFLAGS phys-reg class (not by slot — when
                        # rd==x0 the injection compacts the fflags dest into
                        # dest[0], and for FPU ops it sits at dest[1]).
                        # Two cases:
                        #   - flag-raising FPU op: new_fflags = od[fflags_src]
                        #     | (extracted.flags & 0x1F), where od[fflags_src]
                        #     is the renamed fflags phys value read by
                        #     ReadOperand (the latest spec value).
                        #   - fcsr-family CSR op: result_data = new_csr_val
                        #     (the 8-bit masked composite).
                        # The WriteBack wb_rob_update then forwards the
                        # fflags dest value to the ROB (ADR 0050: retire-time
                        # record; no CSRFile commit write).
                        _cat = getattr(req.inst, "category", "")
                        _fflags_src_idx = max(0, (req.inst.numSrcRegs - 1))
                        _fflags_cur = (
                            req.operands_data[_fflags_src_idx]
                            if (
                                0 <= _fflags_src_idx
                                and _fflags_src_idx < len(req.operands_data)
                            )
                            else 0
                        )
                        for _fd in range(req.dest_count):
                            _fdf = bundle.wbinfo.dest_phys_reg[_fd]
                            if (
                                P.FlatIndexBase_FFlags
                                <= _fdf
                                < P.FlatIndexBase_Misc
                            ):
                                if _cat == "CSR" or (
                                    _cat and _cat.startswith("CSR_")
                                ):
                                    bundle.result_data[_fd].data = (
                                        extracted.new_csr_val & 0xFF
                                    )
                                else:
                                    bundle.result_data[_fd].data = (
                                        _fflags_cur
                                        | (
                                            getattr(extracted, "flags", 0)
                                            & 0x1F
                                        )
                                    ) & 0xFF
                                bundle.result_data[_fd].valid = True
                                import os as _os_ff

                                if _os_ff.environ.get("BGE_DEBUG"):
                                    print(
                                        f"[FU_FFLAGS_DEST] sn={req.seqnum} "
                                        f"pc=0x{getattr(req.inst,'pc',0):x} "
                                        f"cat={_cat} cur=0x{_fflags_cur:x} "
                                        f"flags=0x{getattr(extracted,'flags',0):x} "
                                        f"dst=0x{bundle.result_data[_fd].data:x} "
                                        f"slot={_fd} dcount={req.dest_count}",
                                        flush=True,
                                    )
                                break
                        # Propagate new_csr_val to WBInfo so WriteBack fires
                        # wb_csr_write(csr_num, new_csr_val) with the NEW CSR
                        # value (rs1), NOT the OLD CSR value (result_data[0]).
                        # (Non-fcsr CSRs only — fcsr-family skip wb_csr_write
                        # and flow through the physical fflags chain.)
                        #
                        # Plan-set 2026-08-13 mi-mafetch PRIMARY, aligned by
                        # P16+P17 (plan-set 2026-11-24): misa WARL — the
                        # SHARED pure legalizer (csr_file_cl.
                        # legalize_misa_storage, Spike misa_csr_t::
                        # unlogged_write) resolves the write here where the
                        # writing instruction's npc is known. FUPool_Block_
                        # Spec §3.5 "misa.C WARL" row: a write that clears
                        # misa.C (bit 2) while old has C and inst.npc % 4 != 0
                        # is IGNORED (the WHOLE write — the old OR-C-back let
                        # other bits through). The legalizer also runs the
                        # dependency legalization (D->F, Q->D, V->D) and the
                        # write-mask merge; _write_method applies the same
                        # legalizer (idempotent). inst.npc (= pc + inst_size)
                        # is carried by dispatch.
                        _csr_new_val = extracted.new_csr_val
                        _csr_num_local = getattr(
                            req.inst, "csr_num", 0
                        ) or getattr(result, "csr_num", 0)
                        if _csr_num_local == 0x301:
                            _old_c = getattr(req.inst, "csr_val", None)
                            _npc = getattr(req.inst, "npc", 0)
                            if _old_c is not None:
                                _csr_new_val = legalize_misa_storage(
                                    _old_c,
                                    _csr_new_val,
                                    _npc,
                                    max_isa=s._cfg_misa_default,
                                )
                        bundle.wbinfo.new_csr_val = _csr_new_val

                        # Compute branch_mispredict (FUPool_Block_Spec §3.4).
                        # Compare actual_target (Result.new_npc) against the
                        # predicted target carried in the instruction
                        # metadata (inst.pred_target). pred_target is set by
                        # dispatch from ri_inst_pred_pc, which is propagated
                        # from the BPU via FTQ → fetch → decode → rename.
                        # For predicted-not-taken: pred_target = PC+4.
                        # For predicted-taken:     pred_target = BPU target.
                        # Mispredict iff actual != predicted.
                        #
                        # Guard: only check for branch/jump instructions.
                        # Non-branch instructions have branch_taken=False
                        # and actual_target=0 (no new_npc in result), so
                        # 0 != PC+4 would spuriously flag them as mispredict.
                        #
                        # Trap-only suppression (plan-set NEW PROBLEM 7,
                        # PLAN-GAP EXTENSION 1): a faulting instruction
                        # (bundle.fault_detect=True) that ALSO carries a
                        # nonzero actual_target (return-from-trap: MRET/SRET/
                        # MNRET propagate mepc/sepc via actual_target with
                        # fault_detect=True, fault_type=0) must NOT also set
                        # branch_mispredict. The trap path owns the redirect
                        # for return-from-trap (commit-time trap squash → mepc/
                        # sepc); setting branch_mispredict here would fire an
                        # IEW mispredict squash on the SAME instruction →
                        # two same-SQ squash walks → FreeList double-free.
                        # FUPool_Block_Spec §3.4: branch metadata is valid
                        # only for Branch-cluster ops; Commit §3.7: trapSquash
                        # has priority over IEW squash — the faulted inst
                        # must be redirected by the trap, not by a mispredict.
                        if (
                            extracted.branch_taken or extracted.actual_target
                        ) and not bundle.fault_detect:
                            pred_target = getattr(req.inst, "pred_target", 0)
                            bundle.branch_mispredict = (
                                extracted.actual_target & ((1 << 64) - 1)
                            ) != (pred_target & ((1 << 64) - 1))
                            # DEBUG: trace branch resolution for BGE test
                            import os as _os

                            if _os.environ.get("BGE_DEBUG"):
                                _pc = getattr(req.inst, "pc", 0)
                                print(
                                    f"[BGE_DBG] seq={req.seqnum} pc=0x{_pc:x} "
                                    f"taken={extracted.branch_taken} "
                                    f"actual=0x{extracted.actual_target:x} "
                                    f"pred=0x{pred_target:x} "
                                    f"mispredict={bundle.branch_mispredict}",
                                    flush=True,
                                )
                        else:
                            # Non-branch instruction: clear branch_mispredict
                            # explicitly. Bundles in pending_compute_<cluster>
                            # are REUSED via swap in @update_ff (lines 1416-1422
                            # for 1-cycle ops; swap pattern in shift loops for
                            # multi-cycle). Without this, a stale True from a
                            # previous branch instruction on the same FU persists
                            # and triggers a false mispredict in WriteBack,
                            # redirecting fetch to a wrong target (e.g., fail
                            # handler at 0x800004b0 instead of the correct
                            # fall-through PC). The old comment "non-branch →
                            # branch_mispredict stays False" was WRONG — it stays
                            # at whatever value the previous use left.
                            bundle.branch_mispredict = False
                    else:
                        # No extractor available — just store raw result
                        for d in range(req.dest_count):
                            bundle.result_data[d].valid = True
                else:
                    # No compute method. Two distinct cases (plan-set Part B):
                    #   (1) decoder's ILLEGAL sentinel — Instruction('unknown')
                    #       (mnemonic == 'unknown', opClass No_OpClass, NO
                    #       compute) — an encoding the decoder does not
                    #       recognize. Raise it as an illegal-instruction
                    #       exception via the existing WriteBack→ROB→Commit
                    #       trap path (wb_fault → FaultInfo → mcause=2, mtvec
                    #       redirect). actual_target was cleared to 0 above, so
                    #       fault_addr=0 → Commit redirects to mtvec.
                    #   (2) test-harness SimpleNamespace mocks / any other
                    #       inst without compute (mnemonic != 'unknown') —
                    #       complete benignly so the pipeline doesn't deadlock.
                    # Legal No_OpClass ops WITH compute (fence / fence.i /
                    # sfence.vma) never reach here (guarded by the has-compute
                    # branch above); the discriminator faults ONLY the
                    # decoder's 'unknown' sentinel — never a legal fence,
                    # never a mock.
                    _is_illegal = (
                        req.inst is not None
                        and getattr(req.inst, "mnemonic", None) == "unknown"
                    )
                    bundle.valid = True
                    bundle.seqnum = req.seqnum
                    # P1: carry the ROB slot identity on the completion.
                    bundle.rob_idx = req.rob_idx
                    bundle.alloc_no = req.alloc_no
                    bundle.sre_id = getattr(req, "sre_id", -1)
                    bundle.tid = getattr(req.inst, "tid", 0) if req.inst else 0
                    bundle.squashed = False
                    bundle.dest_count = req.dest_count
                    bundle.wbinfo = req.wbinfo
                    if _is_illegal:
                        bundle.fault_detect = True
                        bundle.fault_type = (
                            RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION
                        )
                    # ADR 0030: copy mem uop routing info for LSQ firing
                    bundle.uop_type = req.uop_type
                    bundle.lq_idx = req.lq_idx
                    bundle.sq_idx = req.sq_idx

                # F1 (grill Q2, 2026-11-18) — tval class table ("detector
                # stamps, Commit writes verbatim"): every execute-time fault
                # producer's verdict is final at this choke point (post
                # compute conversions / post-compute legality refinements /
                # extraction / ma_fetch; the MCONTROL site below overrides
                # on match), so stamp the ARCHITECTURAL tval per its class
                # into bundle.fault_info.fault_addr — the FaultInfo
                # tval-per-class contract. Spike gold semantics (take_trap /
                # the trap classes' tval, verified against the vendored
                # fork):
                #   illegal (2)     -> zero-extended insn encoding
                #   breakpoint (3)  -> fault PC (EBREAK; the trigger site
                #                      below stamps PC/EA per matched class)
                #   misaligned fetch (0/0x100 sentinel) -> misaligned target
                #   misaligned ld/st (4/6) -> EA
                #   access/page (1/5/7/12/13/15) -> faulting VA
                #   ECALL (8/9/11) + interrupts -> 0
                # Guest faults (0x14-0x17) never reach here — they ride the
                # LSQ/MMU FaultInfo descriptor (GVA in fault_addr).
                # fault_type == 0 (return-from-trap) is NOT stamped: the
                # fault_addr overloading carries the mepc/sepc return target
                # (WriteBack fallback, kept in place). WriteBack forwards
                # the stamped tval verbatim to the ROB shared fault slot →
                # Commit head; Commit writes mtval/stval unconditionally.
                if (
                    bundle.fault_detect
                    and bundle.fault_type != 0
                    and bundle.fault_info is not None
                ):
                    _ft = bundle.fault_type
                    if _ft == RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION:
                        _ftval = _tval_insn_encoding(req.inst)
                    elif _ft == RiscvISA.FAULT_TYPE_BREAKPOINT:
                        _ftval = getattr(req.inst, "pc", 0)
                    elif _ft == RiscvISA.FAULT_TYPE_MISALIGNED_FETCH:
                        _ftval = bundle.actual_target
                    elif _ft in (1, 4, 5, 6, 7, 12, 13, 15):
                        _ftval = bundle.eff_addr
                    else:
                        _ftval = 0
                    bundle.fault_info.fault_addr = _ftval & 0xFFFFFFFFFFFFFFFF

                # plan-set Problem 1 (GRILL DECISION 1): MCONTROL trigger
                # match at execute time. Fires for ANY instruction (both
                # the normal compute path and the no-compute path above) —
                # an execute trigger matches inst.pc, a load/store trigger
                # matches the LSU effective address. The trigger fires
                # BEFORE the instruction retires (Spike timing=before), so
                # a faulting branch must NOT also resolve/mispredict: clear
                # the branch metadata so WriteBack cannot redirect fetch to
                # the (wrong) branch target — the trap is taken instead.
                _trig_fault, _trig_tval = _trigger_match_fault(
                    req.inst, bundle.eff_addr, bundle.uop_type
                )
                if _trig_fault:
                    bundle.fault_detect = True
                    bundle.fault_type = _trig_fault
                    # F1 (grill Q2): breakpoint class tval — fault PC for an
                    # execute trigger, EA for a load/store trigger (Spike
                    # take_trigger_action's breakpoint_tval). Overrides the
                    # class-table stamp above.
                    if bundle.fault_info is not None:
                        bundle.fault_info.fault_addr = (
                            _trig_tval & 0xFFFFFFFFFFFFFFFF
                        )
                    bundle.branch_mispredict = False
                    bundle.branch_taken = False
                    bundle.actual_target = 0

                # ADR 0033 §9 STA/STD dealloc-at-issue: STA and STD have no
                # phys-reg dest, so no consumer can depend on them (consumer_mask
                # statically zero). They are deallocated at issue (@update_ff
                # section 1), so fu_real_complete is always a no-op.
                # Fix B: Do NOT buffer STA/STD into pending_fast_path_completes.
                # If the IQ slot is reused between dealloc-at-issue and the
                # stale fu_real_complete firing (1-2 cycles later), the new
                # entry would be incorrectly deallocated (store path deadlock).
                # STA still pipelines through to fire fu_complete_lsq_store
                # at completion (eff_addr handoff).
                # LDA is NOT deallocated at issue (marked issued=True, deallocated
                # at fu_real_complete fired by LSQ) - LDA has phys-reg dest.

            return method

        def _build_operands(inst, operands_data):
            """Build a category-typed Operands dataclass from raw operands_data.

            D4: Handles all categories including LSU_* (STA/LDA uops route to
            FUPool's AddressCalcFU per ADR 0027 Routing B; STD bypasses FUPool
            via ReadOperandMemCL._route_handoff and goes directly to LSQ).
            CSR/System → Int/Branch clusters per IQ spec §2.1.
            Imports are at module level (no runtime ImportError catching).
            """
            category = getattr(inst, "category", None)
            if category is None:
                raise ValueError("Instruction has no category attribute")

            od = operands_data  # shorthand

            # SIG-B transport (design SS3, option i): the dynamic frm for
            # the FPU categories rides the D9 implicit fflags source --
            # the LAST operands_data slot (same slot/expression FUPool
            # uses post-compute for the fflags dest). Its bits [7:5] are
            # the speculative, program-order-correct frm. Default 0
            # (= RNE) when the slot is absent.
            _fflags_idx = max(0, getattr(inst, "numSrcRegs", 1) - 1)
            _frm = (
                (od[_fflags_idx] >> 5) & 0x7
                if 0 <= _fflags_idx < len(od)
                else 0
            )

            # --- Int cluster ---
            if category == "INT_ALU_RR":
                return IntAluRROperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )
            elif category == "INT_ALU_RI":
                return IntAluRIOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    imm=getattr(inst, "imm", 0),
                )
            elif category == "LUI_AUIPC":
                return LuiAuipcOperands(
                    pc_val=getattr(inst, "pc", 0),
                    imm=getattr(inst, "imm", 0),
                )
            elif category == "INT_ALU_CM_MVSA":
                return IntAluCmMVSAOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )
            elif category == "INT_ALU_CM_MV":
                # C.MV (compressed register move): 1 src, 1 dest.  Its
                # compute() produces an IntAluRRResult from src_val_0 only.
                return IntAluRROperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )

            # --- CSR/System (Int cluster per IQ spec §2.1) ---
            # csr_val is the OLD CSR value read by ReadOperand at Execute time
            # (ReadOperand_Block_Spec §1.7, ADR 0011). It is NOT in operands_data
            # (which holds only source-register values from PhysRegFile). Read
            # it from the inst attribute set by ReadOperandBaseCL — same pattern
            # as SYSTEM_PRIV's inst.mepc/inst.priv_mode above.
            elif category == "CSR" or category.startswith("CSR_"):
                _csr_src = od[0] if len(od) > 0 else 0
                import os as _os_csr_op

                if _os_csr_op.environ.get("BGE_DEBUG"):
                    print(
                        f"[CSR_OPERANDS] seq={getattr(inst,'seqnum','?')} "
                        f"pc=0x{getattr(inst,'pc',0):x} csr_num=0x{getattr(inst,'csr_num',0):x} "
                        f"od={[hex(x&0xffffffffffffffff) if isinstance(x,int) else x for x in od[:3]]} "
                        f"csr_val=0x{getattr(inst,'csr_val',0):x} nsrc={getattr(inst,'numSrcRegs','?')}",
                        flush=True,
                    )
                return CsrOperands(
                    src_val_0=_csr_src,
                    csr_val=getattr(inst, "csr_val", 0),
                )
            elif category == "SYSTEM_VSETVL":
                return SystemVsetvlOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                    old_vl=getattr(inst, "old_vl", 0),
                    old_vtype=getattr(inst, "old_vtype", 0),
                    imm=getattr(inst, "imm", 0),
                )
            elif category == "SYSTEM_FENCE":
                return SystemFenceOperands(
                    pred=getattr(inst, "fence_pred", 0),
                    succ=getattr(inst, "fence_succ", 0),
                )
            elif category == "SYSTEM_FENCE_I":
                return SystemFenceIOperands()

            # --- Branch cluster ---
            elif category == "BRANCH":
                _bpc = getattr(inst, "pc", 0)
                _bv0 = od[0] if len(od) > 0 else 0
                _bv1 = od[1] if len(od) > 1 else 0
                return BranchOperands(
                    src_val_0=_bv0,
                    src_val_1=_bv1,
                    pc_val=_bpc,
                    npc_val=getattr(inst, "npc", 0),
                    imm=getattr(inst, "imm", 0),
                )
            elif category == "JUMP_JAL":
                _pc = getattr(inst, "pc", 0)
                _imm = getattr(inst, "imm", 0)
                return JumpJalOperands(
                    pc_val=_pc,
                    npc_val=getattr(inst, "npc", 0),
                    imm=_imm,
                )
            elif category == "JUMP_JALR":
                return JumpJalrOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    npc_val=getattr(inst, "npc", 0),
                    imm=getattr(inst, "imm", 0),
                )
            elif category == "JUMP_CJ":
                return JumpCJOperands(
                    pc_val=getattr(inst, "pc", 0),
                    imm=getattr(inst, "imm", 0),
                )
            elif category == "JUMP_CJR":
                return JumpCJROperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )
            elif category == "JUMP_CM_JALT":
                return JumpCmJaltOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )

            # --- System/Priv (Branch cluster per IQ spec §2.1) ---
            elif category == "SYSTEM_PRIV":
                return SystemPrivOperands(
                    priv_mode=getattr(
                        inst, "priv_mode", 3
                    ),  # default M-mode for bare-metal
                    mepc=getattr(inst, "mepc", 0),
                    sepc=getattr(inst, "sepc", 0),
                    # Plan-set 2026-08-21 bad5: pass pre-extracted mstatus.TSR
                    # so Sret.compute can gate on TSR=1 in S-mode.
                    mstatus_tsr=getattr(inst, "mstatus_tsr", 0),
                )
            elif category == "SYSTEM_MISC_STUB":
                return SystemMiscStubOperands()

            # --- Float cluster ---
            elif category == "FPU_RR":
                # D8: 32-bit single / 16-bit half sources are NaN-boxed in
                # the 64-bit reg.
                _fp_w = _fp_inst_read_width(inst)
                return FpuRROperands(
                    src_val_0=_nan_box_fp_operand(
                        od[0] if len(od) > 0 else 0, _fp_w
                    ),
                    src_val_1=_nan_box_fp_operand(
                        od[1] if len(od) > 1 else 0, _fp_w
                    ),
                    frm=_frm,
                )
            elif category == "FPU_RI":
                _fp_w = _fp_inst_read_width(inst)
                return FpuRIOperands(
                    src_val_0=_nan_box_fp_operand(
                        od[0] if len(od) > 0 else 0, _fp_w
                    ),
                    frm=_frm,
                )
            elif category == "FPU_FMA":
                _fp_w = _fp_inst_read_width(inst)
                return FpuFMAOperands(
                    src_val_0=_nan_box_fp_operand(
                        od[0] if len(od) > 0 else 0, _fp_w
                    ),
                    src_val_1=_nan_box_fp_operand(
                        od[1] if len(od) > 1 else 0, _fp_w
                    ),
                    src_val_2=_nan_box_fp_operand(
                        od[2] if len(od) > 2 else 0, _fp_w
                    ),
                    frm=_frm,
                )
            elif category == "FPU_COMPARE":
                _fp_w = _fp_inst_read_width(inst)
                return FpuCompareOperands(
                    src_val_0=_nan_box_fp_operand(
                        od[0] if len(od) > 0 else 0,
                        _fp_w,
                        seq=getattr(inst, "seqnum", None),
                    ),
                    src_val_1=_nan_box_fp_operand(
                        od[1] if len(od) > 1 else 0,
                        _fp_w,
                        seq=getattr(inst, "seqnum", None),
                    ),
                )
            elif category == "FPU_FLOAT_TO_INT":
                # R6: FMV.X raw bit transfers carry the decode-stamped
                # fp_raw_read marker (default OFF on the Instruction base
                # class; stamped by ReadOperand for the FMV.X classes) and
                # are EXEMPT from D8 NaN-box unboxing -- their compute
                # bodies mask/sign-extend the raw low bits themselves.
                # fcvt/fclass (marker OFF) keep the unboxing below.
                if getattr(inst, "fp_raw_read", False):
                    return FpuFloatToIntOperands(
                        src_val_0=od[0] if len(od) > 0 else 0,
                        frm=_frm,
                    )
                # D8 read-side contract (R2-C): fcvt.w.s / fclass.s etc. read
                # a 32-bit single NaN-boxed in the 64-bit reg -> unbox so the
                # compute body's bits_to_float32(Fs1_bits) never sees a 64-bit
                # value (struct 'I' format crash) and honors the canonical-qNaN
                # rule on a non-0xffffffff box (canonical h-NaN 0x7e00 on a
                # 16-bit read with a non-0xffffffffffff box — Zfh P10).
                return FpuFloatToIntOperands(
                    src_val_0=_nan_box_fp_operand(
                        od[0] if len(od) > 0 else 0,
                        _fp_inst_read_width(inst),
                    ),
                    frm=_frm,
                )
            elif category == "FPU_INT_TO_FLOAT":
                return FpuIntToFloatOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    frm=_frm,
                )
            elif category == "FPU_FLI":
                return FpuFliOperands(imm=getattr(inst, "imm", 0))

            # --- Vector cluster ---
            elif category == "VEC_ALU_VV":
                return VecAluVVOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )
            elif category == "VEC_ALU_VX":
                return VecAluVXOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )
            elif category == "VEC_MASK":
                return VecMaskOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )
            elif category == "VEC_WHOLE_REG_MOVE":
                return VecWholeRegMoveOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )
            elif category == "VEC_SCALAR_MOVE":
                return VecScalarMoveOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )
            elif category == "VEC_EXTRACT_TO_SCALAR":
                return VecExtractToScalarOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )

            # --- LSU (Mem cluster — AddressCalcFU per ADR 0027 Routing B) ---
            # STA/LDA uops route here for eff_addr computation. STD bypasses
            # FUPool via ReadOperandMemCL._route_handoff (goes to LSQ directly).
            elif category == "LSU_INT_LOAD":
                return LsuIntLoadOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )
            elif category == "LSU_INT_STORE":
                return LsuIntStoreOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )
            elif category == "LSU_FLOAT_LOAD":
                return LsuFloatLoadOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )
            elif category == "LSU_FLOAT_STORE":
                return LsuFloatStoreOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )
            elif category == "LSU_ATOMIC":
                # rv64ua: AMO compute() reads rs1 (base) + rs2 (data); produces
                # LsuEaResult(eff_addr). The RMW happens in the LSQ at LQ
                # completion (D4).
                return LsuAtomicOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )
            elif category == "LSU_LR_SC":
                # rv64ua: LR reads rs1 only; SC reads rs1 + rs2 (data). Both
                # produce LsuEaResult(eff_addr); the reservation/result handling
                # is in the LSQ.
                return LsuLrScOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )

            # Unhandled category — fail hard (D3)
            raise ValueError(
                f"Unhandled category in _build_operands: {category}"
            )

        def _fu_operand_rdy():
            return True

        s.fu_operand_int = CalleeIfcCL(
            method=_make_fu_operand_method(Cluster.INT),
            rdy=_fu_operand_rdy,
        )
        s.fu_operand_float = CalleeIfcCL(
            method=_make_fu_operand_method(Cluster.FLOAT),
            rdy=_fu_operand_rdy,
        )
        s.fu_operand_branch = CalleeIfcCL(
            method=_make_fu_operand_method(Cluster.BRANCH),
            rdy=_fu_operand_rdy,
        )
        s.fu_operand_vector = CalleeIfcCL(
            method=_make_fu_operand_method(Cluster.VECTOR),
            rdy=_fu_operand_rdy,
        )
        s.fu_operand_mem = CalleeIfcCL(
            method=_make_fu_operand_method(Cluster.MEM),
            rdy=_fu_operand_rdy,
        )

        # --- freeFU per-cluster (CalleeIfcCL: no-op in fully pipelined model) ---
        # Kept for spec compliance. In the fully-pipelined model, the shift-register
        # self-manages completion — freeFU is a no-op.

        def _make_freefu_method():
            def method(fu_idx):
                pass  # No-op in fully pipelined model

            return method

        def _freefu_rdy():
            return True

        s.freeFU_int = CalleeIfcCL(
            method=_make_freefu_method(), rdy=_freefu_rdy
        )
        s.freeFU_float = CalleeIfcCL(
            method=_make_freefu_method(), rdy=_freefu_rdy
        )
        s.freeFU_branch = CalleeIfcCL(
            method=_make_freefu_method(), rdy=_freefu_rdy
        )
        s.freeFU_vector = CalleeIfcCL(
            method=_make_freefu_method(), rdy=_freefu_rdy
        )
        s.freeFU_mem = CalleeIfcCL(
            method=_make_freefu_method(), rdy=_freefu_rdy
        )

        # -------------------------------------------------------------------
        # CallerIfcCL outputs: fu_complete, fu_drained
        # ADR 0030: fu_complete_lsq_load/store - direct FUPool->LSQ eff_addr
        # ADR 0028: fu_or_lsq_done_idx removed (IQ entry freed at issue time)
        # ADR 0033 §10: fu_real_complete — FUPool fires (cluster_id, iq_local_id)
        #               to IQ parent for IQ entry dealloc + consumer wakeup.
        #               LSQ also fires this for LDA completion (Layer 4d).
        # ADR 0033 §10 Primary path: sb_setReg — FUPool fires
        #               dest_phys_reg directly to Scoreboard at completion
        #               cycle N (replaces legacy WriteBack→sb_setReg at N+1).
        #               Gated on `not squashed` (squashed completions suppress
        #               sb_setReg per §10 squashed-completion special case).
        #               Skipped for LDA (LSQ owns sb_setReg for LDA) and
        #               STA/STD (no dest reg, fu_real_complete fired at issue).
        # NOTE (ADR 0040 FINAL DESIGN 2026-08-21): the per-CSR trap/return
        # update is NO LONGER a trap_write CallerIfcCL out of FUPool — the
        # post-compute block sets bundle.trap_updates (computed, never
        # applied) and Commit calls csr_file.trap_write at the ROB head.
        # -------------------------------------------------------------------
        s.fu_complete = CallerIfcCL(Type=FUCompleteBundle)
        s.fu_complete_lsq_load = CallerIfcCL(
            Type=None
        )  # ADR 0030: LDA -> LSQ.execute_load
        s.fu_complete_lsq_store = CallerIfcCL(
            Type=None
        )  # ADR 0030: STA -> LSQ.execute_store_addr
        s.fu_real_complete = CallerIfcCL(
            Type=None
        )  # ADR 0033 §10: (cluster_id, iq_local_id)
        s.fu_early_complete = CallerIfcCL(
            Type=None
        )  # ADR 0033 §12: speculative early-ack (cluster_id, iq_local_id)
        s.sb_setReg = CallerIfcCL()  # ADR 0033 §10 Primary: dest_phys_reg

        # -------------------------------------------------------------------
        # ADR 0033 §12 Q16: ic_squash CalleeIfcCL — force-early-complete
        # on squash. When a squash event arrives for an in-flight FU
        # instruction, FUPool fires fu_early_complete IMMEDIATELY (bypasses
        # normal issue + op_lat - ISS_LAT timing). This unblocks dependents
        # sooner, speeding up squashed-region IQ drain under lazy squash.
        # FU computation is NOT cancelled (CL model simplification);
        # fu_real_complete still fires at natural completion for IQ dealloc.
        # -------------------------------------------------------------------
        def _ic_squash_method(
            tid, seqnum, max_seqnum=0,
            boundary_pos=None, max_sn_pos=None,
        ):
            # Iterate all in-flight (pending_compute_*) and completed-but-
            # not-yet-fired (state_complete_*) bundles for matching (tid,
            # seqnum). Fire fu_early_complete immediately for matches.
            # The IQ's acked_mask state machine is idempotent - re-ack on
            # natural completion is a no-op (same bit set twice).
            #
            # BUGFIX 1: Also mark in-flight bundles with boundary < seqnum <=
            # max_seqnum as squashed=True. These are pre-squash (wrong-path)
            # completions still in FUPool's pipeline.
            #
            # max_seqnum gates the squash: bundles with seqnum > max_seqnum
            # are from the recovery path (fetched after squash redirect) and
            # must NOT be squashed. Without this gate, a delayed ic_squash
            # (mispredict signal path: FUPool -> WB -> IEW -> ic_squash takes
            # 1+ cycles) incorrectly squashes recovery-path bundles that
            # entered FUPool during the delay.
            #
            # BUGFIX 2: Marking these bundles as squashed=True also enables
            # IQ deallocation. up_fire_completions scans pending_compute_* for
            # squashed non-LDA entries and fires fu_real_complete (fast-path
            # dealloc). Without this mark, the IQ entry stays valid
            # (issued=True) forever because up_fire_completions skips
            # fu_real_complete when bundle.squashed=False. This causes the IQ
            # slot to leak, eventually stalling the pipeline when all slots
            # are occupied by squashed-but-not-deallocated entries.
            # LDA bundles are excluded (LSQ owns fu_real_complete for LDA).
            # The IQ's fu_real_complete is idempotent — if the entry was
            # already deallocated (e.g., squashed-at-issue fast-path), the
            # second call is a no-op (entry["valid"] guard in up_commit 3c).
            import os as _os

            _dbg = _os.environ.get("BGE_DBG", "")
            if _dbg:
                print(
                    f"[IC_SQUASH] tid={tid} seqnum={seqnum}",
                    flush=True,
                )
            for arr_idx in range(10):
                # R23/R_FV02 fix: indexed iteration over the 10 in-flight
                # bundle arrays (5 clusters × {pending_compute, state_complete}).
                # Local tuple is built fresh each call so it tracks @update_ff
                # reassignments of state_* arrays (reset branch replaces them).
                if arr_idx == 0:
                    bundle_arr = s.pending_compute_int
                elif arr_idx == 1:
                    bundle_arr = s.pending_compute_float
                elif arr_idx == 2:
                    bundle_arr = s.pending_compute_branch
                elif arr_idx == 3:
                    bundle_arr = s.pending_compute_vector
                elif arr_idx == 4:
                    bundle_arr = s.pending_compute_mem
                elif arr_idx == 5:
                    bundle_arr = s.state_complete_int
                elif arr_idx == 6:
                    bundle_arr = s.state_complete_float
                elif arr_idx == 7:
                    bundle_arr = s.state_complete_branch
                elif arr_idx == 8:
                    bundle_arr = s.state_complete_vector
                else:
                    bundle_arr = s.state_complete_mem
                for fu in range(s.cfg_max_num_fus):
                    b = bundle_arr[fu]
                    if b.valid and b.tid == tid:
                        # P7: the seqnum paths (force-match + window) were
                        # REMOVED by directive — a squash without its
                        # boundary position is a hard error.
                        if boundary_pos is None:
                            raise RuntimeError(
                                "P7: FUPool ic_squash without a boundary "
                                "position — the seqnum fallback was removed "
                                "by directive"
                            )
                        _b_an = getattr(b, "alloc_no", None)
                        if _b_an is None:
                            raise RuntimeError(
                                "P7: FUPool in-flight bundle without an "
                                f"alloc position (seq={b.seqnum}) — the "
                                "seqnum fallback was removed by directive"
                            )
                        if _b_an == boundary_pos:
                            # ADR 0033 §12 Q16: force-early-complete fires
                            # immediately, bypassing normal speculation timing.
                            if _dbg:
                                print(
                                    f"  MATCH arr[{arr_idx}][{fu}] "
                                    f"seq={b.seqnum} -> fu_early_complete",
                                    flush=True,
                                )
                            # D4-race fix: carry the producer seqnum so the IQ
                            # suppresses the broadcast if this local index has
                            # been recycled to a younger load (defense-in-depth,
                            # mirrors the LSQ shift-entry payload).
                            s.fu_early_complete(
                                b.wbinfo.cluster_id,
                                b.wbinfo.iq_local_id,
                                b.seqnum,
                            )
                        elif _b_an > boundary_pos:
                            # P7: position-domain window.  Only squash
                            # pre-squash bundles; recovery-path bundles
                            # (younger than max) must survive.
                            if (
                                max_sn_pos is not None
                                and max_sn_pos >= 0
                                and _b_an > max_sn_pos
                            ):
                                continue
                            # Mark in-flight pre-squash bundles as squashed
                            # so WB's safety net doesn't need to catch them.
                            # pending_fast_path_completes buffers
                            # (cluster_id, iq_local_id) for up_fire_completions
                            # to fire fu_real_complete (fast-path dealloc).
                            # P3 (plan-set 2026-09-05 round 4): LDA is
                            # INCLUDED (Q12-for-LDA) — an in-flight squashed
                            # LDA's IQ slot is freed by the fast path; the
                            # bundle's up_fire_completions LDA branch skips
                            # fu_complete_lsq_load when squashed.
                            # Fix B: STA/STD excluded (deallocated at issue,
                            # stale fu_real_complete corrupts reused slots).
                            if _dbg:
                                print(
                                    f"  MARK  arr[{arr_idx}][{fu}] "
                                    f"seq={b.seqnum} -> squashed=True",
                                    flush=True,
                                )
                            b.squashed = True
                            if b.uop_type not in (
                                MemUopType.STA,
                                MemUopType.STD,
                                MemUopType.AMO,
                                MemUopType.SC,
                            ):
                                # R24 fix: pre-allocated fixed-size buffer +
                                # count instead of .append().
                                s.pending_fast_path_completes[
                                    s.pending_fast_path_completes_count
                                ] = (b.wbinfo.cluster_id, b.wbinfo.iq_local_id)
                                s.pending_fast_path_completes_count += 1
            # FUPool Block Spec §3.6: pipelined FU squash must also flush
            # shift-register pipeline entries younger than the squash seqnum.
            # state_pipeline_*[fu][stage] holds in-flight bundles for FUs with
            # op_lat > 1 (multi-cycle shift-register pipeline). Without this,
            # an older branch (seq=489) currently in the shift register is NOT
            # marked squashed; when it reaches state_complete_* on the next
            # tick, up_fire_completions fires fu_complete with squashed=False,
            # and WriteBack invokes the mispredict handler for an instruction
            # that was supposed to be squashed — causing an incorrect redirect
            # (observed in rv64ui-p-bge: PC goes to 0x80000208 instead of
            # 0x800001a4). The shift-register tuple-swap moves object
            # references, so the squashed flag set here persists into
            # state_complete_* at the next tick.
            for arr_idx in range(5):
                # R23/R_FV02 fix: indexed iteration over the 5 cluster
                # state_pipeline_* arrays.
                if arr_idx == 0:
                    pipeline_arr = s.state_pipeline_int
                elif arr_idx == 1:
                    pipeline_arr = s.state_pipeline_float
                elif arr_idx == 2:
                    pipeline_arr = s.state_pipeline_branch
                elif arr_idx == 3:
                    pipeline_arr = s.state_pipeline_vector
                else:
                    pipeline_arr = s.state_pipeline_mem
                for fu in range(s.cfg_max_num_fus):
                    for stage in range(s.cfg_max_op_latency):
                        b = pipeline_arr[fu][stage]
                        if b.valid and b.tid == tid:
                            # P7: the seqnum paths (force-match + window)
                            # were REMOVED by directive.
                            if boundary_pos is None:
                                raise RuntimeError(
                                    "P7: FUPool pipeline squash without a "
                                    "boundary position — the seqnum "
                                    "fallback was removed by directive"
                                )
                            _b_an = getattr(b, "alloc_no", None)
                            if _b_an is None:
                                raise RuntimeError(
                                    "P7: FUPool pipeline bundle without an "
                                    f"alloc position (seq={b.seqnum}) — the "
                                    "seqnum fallback was removed by directive"
                                )
                            if _b_an == boundary_pos:
                                # ADR 0033 §12 Q16: force-early-complete fires
                                # immediately for the matching instruction too.
                                if _dbg:
                                    print(
                                        f"  MATCH pipeline[{fu}][{stage}] "
                                        f"seq={b.seqnum} -> fu_early_complete",
                                        flush=True,
                                    )
                                # D4-race fix: carry the producer seqnum (see
                                # the state_complete_* fire above).
                                s.fu_early_complete(
                                    b.wbinfo.cluster_id,
                                    b.wbinfo.iq_local_id,
                                    b.seqnum,
                                )
                            elif _b_an > boundary_pos:
                                # P7: position-domain window (same as the
                                # loop above).
                                if (
                                    max_sn_pos is not None
                                    and max_sn_pos >= 0
                                    and _b_an > max_sn_pos
                                ):
                                    continue
                                # Spec §3.6: flush_younger - mark as squashed.
                                if _dbg:
                                    print(
                                        f"  MARK  pipeline[{fu}][{stage}] "
                                        f"seq={b.seqnum} -> squashed=True",
                                        flush=True,
                                    )
                                b.squashed = True
                                if b.uop_type not in (
                                    MemUopType.STA,
                                    MemUopType.STD,
                                    MemUopType.AMO,
                                    MemUopType.SC,
                                ):
                                    # R24 fix: pre-allocated fixed-size buffer +
                                    # count instead of .append().
                                    s.pending_fast_path_completes[
                                        s.pending_fast_path_completes_count
                                    ] = (
                                        b.wbinfo.cluster_id,
                                        b.wbinfo.iq_local_id,
                                    )
                                    s.pending_fast_path_completes_count += 1

        def _ic_squash_rdy():
            # R20: references pending_fast_path_completes (the buffer written
            # via subscript in _ic_squash_method) AND
            # pending_fast_path_completes_count (occupancy tracker).
            # len(s.pending_fast_path_completes) == cfg_max_fast_path_completes
            # (the array is pre-allocated to that size), so the capacity check
            # gates against buffer overflow. cfg_max_fast_path_completes is
            # sized to worst-case per-cycle appends, so this is essentially
            # always True in practice but satisfies the rdy-checks-pending
            # invariant required by R20.
            return s.pending_fast_path_completes_count < len(
                s.pending_fast_path_completes
            )

        s.ic_squash = CalleeIfcCL(
            method=_ic_squash_method,
            rdy=_ic_squash_rdy,
        )

        # -------------------------------------------------------------------
        # ADR 0033 §9 Q12 + STA/STD dealloc-at-issue fast path buffer.
        # Layer 1 (fu_operand_method) appends (cluster_id, iq_local_id) when:
        #   - squashed==True AND uop_type != STA/STD/AMO/SC
        #     (Q12: skip op_lat; P3 round 4: LDA included — Q12-for-LDA)
        #   - uop_type in (STA, STD)              (no consumers can depend)
        # ic_squash also appends for in-flight bundles with seqnum > boundary
        #   and uop_type != STA/STD/AMO/SC (lazy-squash fast-path dealloc).
        # Registered: fu_operand/ic_squash append to pending_fast_path_completes,
        # @update_ff commits to state_fast_path_completes, up_fire_completions
        # reads state_fast_path_completes. This breaks the same-cycle dependency
        # between fu_operand (called by RO.up_process) and up_fire_completions
        # (which fires fu_complete -> WB.bypass_query), enabling M(fu_complete)<M(bypass_query).
        #
        # R_FV07/R24/R_FV02 fix: pre-allocate fixed-size arrays + counts
        # (no .append, no len() bound). fu_operand/ic_squash write at
        # pending_fast_path_completes_count, @update_ff commits via
        # reference swap + count transfer, up_fire_completions iterates
        # range(cfg_max_fast_path_completes) with count guard.
        # -------------------------------------------------------------------
        s.pending_fast_path_completes = [None] * s.cfg_max_fast_path_completes
        s.pending_fast_path_completes_count = 0
        s.state_fast_path_completes = [None] * s.cfg_max_fast_path_completes
        s.state_fast_path_completes_count = 0

        # -------------------------------------------------------------------
        # Layer 4: @update_once — fire fu_complete for all pending_complete
        # entries.
        # -------------------------------------------------------------------
        @update_once
        def up_fire_completions():
            # Fire completions for all clusters.
            # R15: Don't clear state_complete_* here — set pending_complete_fired_
            # flag instead. The slot is recycled by @update_ff (up_shift) at the
            # start of next tick, before shifting new completions in.
            #
            # ADR 0033 §10: also fire fu_real_complete(cluster_id, iq_local_id)
            # for normal (non-squashed, non-LDA, non-STA, non-STD) completions.
            # - Squashed: already fired at issue via Q12 fast path
            #   (P3 round 4: Q12 fast path INCLUDES LDA — Q12-for-LDA; the
            #   squashed LDA bundle below skips fu_complete_lsq_load)
            # - LDA (non-squashed): LSQ owns fu_real_complete (Layer 4d)
            # - STA/STD: already fired at issue (dealloc-at-issue)
            _mem_skip = (
                MemUopType.LDA,
                MemUopType.STA,
                MemUopType.STD,
                MemUopType.AMO,
                MemUopType.SC,
            )
            # Int cluster
            for fu in range(s.cfg_num_fus_int):
                if s.state_complete_int[fu].valid:
                    bundle = s.state_complete_int[fu]
                    s.pending_complete_fired_int[fu] = True
                    s.fu_complete(bundle)
                    if (
                        not bundle.squashed
                        and bundle.uop_type not in _mem_skip
                    ):
                        s.fu_real_complete(
                            bundle.wbinfo.cluster_id, bundle.wbinfo.iq_local_id
                        )
                        # ADR 0033 §10 Primary path: fire sb_setReg for each
                        # dest reg at the same cycle as fu_real_complete (N).
                        # Gated on `not squashed` (suppressed for squashed).
                        # NOTE: fu_early_complete is NOT fired here. Per ADR
                        # 0033 §12, speculative early-ack must fire EARLIER
                        # (issue + op_lat - lead) to hide wakeup latency.
                        # Firing it at completion cycle (same cycle as
                        # fu_real_complete) causes double-decrement because
                        # acked_mask is only committed in @update_ff §3e
                        # (runs AFTER this @update_once). Both methods read
                        # acked_mask=0 and broadcast the full consumer_mask.
                        # Speculative early-ack for fixed-latency FUs is owned
                        # by the Q16 ic_squash path; LDA early-ack is owned
                        # by LSQ's L1/L2 shift registers.
                        # R_FV02 fix: range bound is cfg_max_dest_regs (constant);
                        # guard with bundle.dest_count (runtime) via early break.
                        for d in range(s.cfg_max_dest_regs):
                            if d >= bundle.dest_count:
                                break
                            s.sb_setReg(bundle.wbinfo.dest_phys_reg[d])
            # Float cluster
            for fu in range(s.cfg_num_fus_float):
                if s.state_complete_float[fu].valid:
                    bundle = s.state_complete_float[fu]
                    s.pending_complete_fired_float[fu] = True
                    s.fu_complete(bundle)
                    if (
                        not bundle.squashed
                        and bundle.uop_type not in _mem_skip
                    ):
                        s.fu_real_complete(
                            bundle.wbinfo.cluster_id, bundle.wbinfo.iq_local_id
                        )
                        # ADR 0033 §10 Primary path: sb_setReg per dest
                        # R_FV02 fix: range bound is cfg_max_dest_regs (constant);
                        # guard with bundle.dest_count (runtime) via early break.
                        for d in range(s.cfg_max_dest_regs):
                            if d >= bundle.dest_count:
                                break
                            s.sb_setReg(bundle.wbinfo.dest_phys_reg[d])
            # Branch cluster
            for fu in range(s.cfg_num_fus_branch):
                if s.state_complete_branch[fu].valid:
                    bundle = s.state_complete_branch[fu]
                    s.pending_complete_fired_branch[fu] = True
                    s.fu_complete(bundle)
                    if (
                        not bundle.squashed
                        and bundle.uop_type not in _mem_skip
                    ):
                        s.fu_real_complete(
                            bundle.wbinfo.cluster_id, bundle.wbinfo.iq_local_id
                        )
                        # ADR 0033 §10 Primary path: sb_setReg per dest
                        # R_FV02 fix: range bound is cfg_max_dest_regs (constant);
                        # guard with bundle.dest_count (runtime) via early break.
                        for d in range(s.cfg_max_dest_regs):
                            if d >= bundle.dest_count:
                                break
                            s.sb_setReg(bundle.wbinfo.dest_phys_reg[d])
            # Vector cluster
            for fu in range(s.cfg_num_fus_vector):
                if s.state_complete_vector[fu].valid:
                    bundle = s.state_complete_vector[fu]
                    s.pending_complete_fired_vector[fu] = True
                    s.fu_complete(bundle)
                    if (
                        not bundle.squashed
                        and bundle.uop_type not in _mem_skip
                    ):
                        s.fu_real_complete(
                            bundle.wbinfo.cluster_id, bundle.wbinfo.iq_local_id
                        )
                        # ADR 0033 §10 Primary path: sb_setReg per dest
                        # R_FV02 fix: range bound is cfg_max_dest_regs (constant);
                        # guard with bundle.dest_count (runtime) via early break.
                        for d in range(s.cfg_max_dest_regs):
                            if d >= bundle.dest_count:
                                break
                            s.sb_setReg(bundle.wbinfo.dest_phys_reg[d])
            # Mem cluster
            for fu in range(s.cfg_num_fus_mem):
                if s.state_complete_mem[fu].valid:
                    bundle = s.state_complete_mem[fu]
                    s.pending_complete_fired_mem[fu] = True
                    # ADR 0030: fire eff_addr directly to LSQ for STA/LDA uops.
                    # For LDA/STA, skip fu_complete — the address calc FU
                    # produces eff_addr, not register data. The real register
                    # write comes from lsq_execute_resp (load data) or is not
                    # needed (store address). Only fire fu_complete for
                    # non-LDA/STA uops (e.g. Zcmp push/pop that update sp).
                    if bundle.uop_type == MemUopType.LDA:
                        if bundle.squashed:
                            # P3 (plan-set 2026-09-05 round 4, Q12-for-LDA):
                            # a squashed LDA bundle fires NO LSQ/WB/sb
                            # interaction here. Its fu_real_complete was
                            # already buffered via the Q12 fast path
                            # (fu_operand squashed bypass or ic_squash —
                            # both now include LDA) and fires from
                            # state_fast_path_completes in this same
                            # up_fire_completions pass. Drain invariant: the
                            # IQ slot is freed by that fire; the load never
                            # reaches the LSQ (no execute_load, no
                            # lsq_execute_resp, no LQ/mem-pipeline state —
                            # squashed reqs never computed eff-addr).
                            pass
                        elif bundle.fault_detect:
                            # plan-set Problem 1 (GRILL DECISION 1): route
                            # a FAULTED load to WB instead of the LSQ — the
                            # MCONTROL load trigger fires BEFORE the memory
                            # access (Spike timing=before), so the load must
                            # NOT read memory. Mirror the STA fault precedent
                            # (plan-set 2026-08-12 EXTENSION 3): fu_complete
                            # carries fault_detect/fault_type → WB wb_fault →
                            # ROB FaultInfo(3) → Commit mtvec mcause=3. The
                            # LDA is NOT deallocated at issue (LSQ owns that
                            # for normal loads), so replicate the ADR 0033
                            # §10 completion side effects here (fu_real_complete
                            # + sb_setReg) since the load never reaches the LSQ.
                            s.fu_complete(bundle)
                            if not bundle.squashed:
                                s.fu_real_complete(
                                    bundle.wbinfo.cluster_id,
                                    bundle.wbinfo.iq_local_id,
                                )
                                for d in range(s.cfg_max_dest_regs):
                                    if d >= bundle.dest_count:
                                        break
                                    s.sb_setReg(bundle.wbinfo.dest_phys_reg[d])
                        else:
                            # ADR 0033 §10: forward cluster_id/iq_local_id so
                            # LSQ can fire fu_real_complete at LDA completion.
                            # These come from the bundle's wbinfo (set by
                            # fu_operand_method when the LDA was issued).
                            s.fu_complete_lsq_load(
                                bundle.lq_idx,
                                bundle.eff_addr,
                                bundle.tid,
                                bundle.squashed,
                                False,
                                bundle.wbinfo.cluster_id,
                                bundle.wbinfo.iq_local_id,
                            )
                            # ADR 0033 §9: LSQ owns fu_real_complete for LDA
                            # ADR 0033 §10: LSQ also owns sb_setReg for LDA
                            # (fired at LDA completion, not here)
                    elif bundle.uop_type == MemUopType.STA:
                        if bundle.fault_detect:
                            # plan-set 2026-08-12 EXTENSION 3 (grill-approved):
                            # route faulted store bundles to WB instead of the
                            # LSQ. The LSQ's execute_store_addr has NO
                            # illegal-instruction fault path — a faulted store
                            # routed there would commit and write memory
                            # (rv64mi-p-csr test 13: fsw with mstatus.FS=off
                            # must trap). fu_complete carries fault_detect/
                            # fault_type → WB wb_fault → ROB FaultInfo(2) →
                            # Commit mtvec mcause=2, so the store never
                            # commits/writes memory. Applies to ALL faulted
                            # mem-store bundles (FS-trap + any future store
                            # fault). FUPool_Block_Spec §2.4 operand-dependent
                            # fault precedent. STA has no dest reg (no
                            # sb_setReg) and fu_real_complete fired at issue
                            # (ADR 0033 §9), so fu_complete is the ONLY firing
                            # here — the store goes EITHER to WB (faulted) OR
                            # to the LSQ (normal), never both.
                            s.fu_complete(bundle)
                        else:
                            s.fu_complete_lsq_store(
                                bundle.sq_idx,
                                bundle.eff_addr,
                                bundle.tid,
                                bundle.squashed,
                                bundle.wbinfo.cluster_id,
                                bundle.wbinfo.iq_local_id,
                            )
                            # ADR 0033 §9: STA fired fu_real_complete at issue
                            # ADR 0033 §10: STA has no dest reg → no sb_setReg
                    elif bundle.uop_type == MemUopType.AMO:
                        if bundle.fault_detect:
                            # F4 C-9 (plan-set 2026-11-18 grill Q1=B): a
                            # faulted AMO (misaligned C-9 raise / trigger /
                            # FS-…) follows the LDA/STA faulted rows — fault
                            # routing ONLY, NO fu_complete_lsq_*: the
                            # misaligned AMO must NOT reach the memory system
                            # (no partial effect, no RMW, no SQ write; ADR
                            # 0043 §10 C-9, Q1=B). fu_complete carries
                            # fault_detect/fault_type → WB wb_fault → ROB
                            # FaultInfo → Commit trap (mtval=EA via F1's tval
                            # class table). The dispatch-allocated LQ/SQ pair
                            # is reclaimed by the normal commit_loads/
                            # commit_stores pops (the trigger-match
                            # faulted-load path proves this works today).
                            # AMO has an LDA lifecycle (fu_real_complete +
                            # sb_setReg are LSQ-owned for normal AMOs), so
                            # replicate them here like the LDA faulted row.
                            s.fu_complete(bundle)
                            if not bundle.squashed:
                                s.fu_real_complete(
                                    bundle.wbinfo.cluster_id,
                                    bundle.wbinfo.iq_local_id,
                                )
                                for d in range(s.cfg_max_dest_regs):
                                    if d >= bundle.dest_count:
                                        break
                                    s.sb_setReg(bundle.wbinfo.dest_phys_reg[d])
                        else:
                            # rv64ua (D1): AMO combined uop — ONE eff_addr
                            # fires BOTH the LQ (old-value read) and the SQ
                            # (write) via ADR 0030. LDA-lifecycle:
                            # fu_real_complete + sb_setReg are LSQ-owned
                            # (fired at LQ completion).
                            s.fu_complete_lsq_load(
                                bundle.lq_idx,
                                bundle.eff_addr,
                                bundle.tid,
                                bundle.squashed,
                                False,
                                bundle.wbinfo.cluster_id,
                                bundle.wbinfo.iq_local_id,
                            )
                            s.fu_complete_lsq_store(
                                bundle.sq_idx,
                                bundle.eff_addr,
                                bundle.tid,
                                bundle.squashed,
                                bundle.wbinfo.cluster_id,
                                bundle.wbinfo.iq_local_id,
                            )
                    elif bundle.uop_type == MemUopType.SC:
                        if bundle.fault_detect:
                            # F4 C-9 (plan-set 2026-11-18 grill Q1=B): a
                            # faulted SC follows the LDA/STA faulted rows —
                            # fault routing ONLY, NO fu_complete_lsq_store
                            # (the misaligned SC must NOT reach the memory
                            # system — no reservation check, no partial
                            # effect; ADR 0043 §10 C-9). SC is NOT
                            # deallocated at issue (LDA lifecycle; the LSQ
                            # normally fires fu_real_complete + sb_setReg at
                            # the SC result writeback — SC write dependency),
                            # so replicate them here like the LDA faulted
                            # row. The dispatch-allocated SQ entry is
                            # reclaimed by the normal commit_stores pop.
                            s.fu_complete(bundle)
                            if not bundle.squashed:
                                s.fu_real_complete(
                                    bundle.wbinfo.cluster_id,
                                    bundle.wbinfo.iq_local_id,
                                )
                                for d in range(s.cfg_max_dest_regs):
                                    if d >= bundle.dest_count:
                                        break
                                    s.sb_setReg(bundle.wbinfo.dest_phys_reg[d])
                        else:
                            # rv64ua: SC persistent uop — fires the store
                            # address (like STA) but is NOT deallocated at
                            # issue (LDA lifecycle); the LSQ fires
                            # fu_real_complete + sb_setReg at the SC result
                            # writeback (SC write dependency).
                            s.fu_complete_lsq_store(
                                bundle.sq_idx,
                                bundle.eff_addr,
                                bundle.tid,
                                bundle.squashed,
                                bundle.wbinfo.cluster_id,
                                bundle.wbinfo.iq_local_id,
                            )
                    else:
                        # Non-LDA/STA mem uops (e.g. Zcmp push/pop with
                        # sp update, or STD): fire normal fu_complete for
                        # reg write. ADR 0033 §9: STD fired fu_real_complete
                        # at issue; for other non-squashed uops, fire it now.
                        s.fu_complete(bundle)
                        if (
                            not bundle.squashed
                            and bundle.uop_type != MemUopType.STD
                        ):
                            s.fu_real_complete(
                                bundle.wbinfo.cluster_id,
                                bundle.wbinfo.iq_local_id,
                            )
                            # ADR 0033 §10 Primary path: sb_setReg per dest
                            # R_FV02 fix: range bound is cfg_max_dest_regs (constant);
                            # guard with bundle.dest_count (runtime) via early break.
                            for d in range(s.cfg_max_dest_regs):
                                if d >= bundle.dest_count:
                                    break
                                s.sb_setReg(bundle.wbinfo.dest_phys_reg[d])

            # ADR 0033 §9 Q12 + STA/STD dealloc-at-issue fast path.
            # Fire fu_real_complete from committed state_fast_path_completes
            # (written by fu_operand/ic_squash -> @update_ff commit).
            # Reading committed state (not pending) breaks the same-cycle
            # dependency with fu_operand, enabling M(fu_operand)<U(up_fire).
            # R_FV02 fix: range bound is cfg_max_fast_path_completes (constant);
            # guard with state_fast_path_completes_count (runtime) via early break.
            for i in range(s.cfg_max_fast_path_completes):
                if i >= s.state_fast_path_completes_count:
                    break
                entry = s.state_fast_path_completes[i]
                s.fu_real_complete(entry[0], entry[1])
            # No clear here: state_fast_path_completes is overwritten by
            # @update_ff (commits pending_fast_path_completes -> state_).
            # Writing state_* in @update_once violates R_VAR.

        s.up_fire_completions = up_fire_completions

        # -------------------------------------------------------------------
        # Constraints (Known Trap #3: M<U for CalleeIfcCL -> @update_once).
        #
        # ic_squash modifies state_complete_* and pending_compute_* bundles.
        # up_fire_completions reads both to decide whether to fire sb_setReg
        # and fu_real_complete. Without M<U, the scheduler may run
        # up_fire_completions BEFORE ic_squash, causing sb_setReg and
        # fu_real_complete to fire for squashed instructions.
        #
        # fu_operand_* appends to pending_fast_path_completes (registered via
        # @update_ff -> state_fast_path_completes). up_fire_completions reads
        # state_fast_path_completes (committed), so NO M(fu_operand)<U(up_fire)
        # constraint is needed - @update_ff always runs before @update_once,
        # so up_fire_completions sees the previous cycle's committed data.
        # This breaks the cycle with M(fu_complete)<M(bypass_query) in WriteBack.
        # -------------------------------------------------------------------
        s.add_constraints(
            M(s.ic_squash) < U(up_fire_completions),
            M(s.ic_squash.rdy) < U(up_fire_completions),
        )

        # -------------------------------------------------------------------
        # Layer 5: @update_ff — shift pipelines, load pending_compute,
        # set pending_complete for tail-shift-out.
        #
        # R16: no interface calls inside @update_ff.
        # R23/R_FV02: all loops use range(s.cfg_*) with compile-time bounds.
        # R_FV08: no getattr() — explicit per-cluster code.
        # R17: reset values match construct init via same const_func calls.
        #
        # Shift strategy: uniformly shift all stages (0..max_op_latency-1)
        # each cycle. Stages beyond a FU's op_lat are always empty, so
        # shifting them is harmless. Completion fires when the stage at
        # index (op_lat - 1) is valid — checked via indexing, not range().
        # -------------------------------------------------------------------

        @update_ff
        def up_shift():
            if s.reset:
                # R17: reset values match construct init
                s.state_pipeline_int = _make_pipeline_stages()
                s.state_pipeline_float = _make_pipeline_stages()
                s.state_pipeline_branch = _make_pipeline_stages()
                s.state_pipeline_vector = _make_pipeline_stages()
                s.state_pipeline_mem = _make_pipeline_stages()
                s.state_in_flight_int = _make_in_flight_counts()
                s.state_in_flight_float = _make_in_flight_counts()
                s.state_in_flight_branch = _make_in_flight_counts()
                s.state_in_flight_vector = _make_in_flight_counts()
                s.state_in_flight_mem = _make_in_flight_counts()
                s.pending_compute_int = _make_pending_compute()
                s.pending_compute_float = _make_pending_compute()
                s.pending_compute_branch = _make_pending_compute()
                s.pending_compute_vector = _make_pending_compute()
                s.pending_compute_mem = _make_pending_compute()
                s.state_complete_int = _make_pending_compute()
                s.state_complete_float = _make_pending_compute()
                s.state_complete_branch = _make_pending_compute()
                s.state_complete_vector = _make_pending_compute()
                s.state_complete_mem = _make_pending_compute()
                s.pending_complete_fired_int = _make_fired_flags()
                s.pending_complete_fired_float = _make_fired_flags()
                s.pending_complete_fired_branch = _make_fired_flags()
                s.pending_complete_fired_vector = _make_fired_flags()
                s.pending_complete_fired_mem = _make_fired_flags()
                s.state_rr_ptr_int = 0
                s.state_rr_ptr_float = 0
                s.state_rr_ptr_branch = 0
                s.state_rr_ptr_vector = 0
                s.state_rr_ptr_mem = 0
                s.state_drain_int = 0
                s.state_drain_float = 0
                s.state_drain_branch = 0
                s.state_drain_vector = 0
                s.state_drain_mem = 0
                # R17/R_FV07: pre-allocated arrays + count match construct init.
                s.pending_fast_path_completes = [
                    None
                ] * s.cfg_max_fast_path_completes
                s.pending_fast_path_completes_count = 0
                s.state_fast_path_completes = [
                    None
                ] * s.cfg_max_fast_path_completes
                s.state_fast_path_completes_count = 0
            else:
                # Commit pending_fast_path_completes -> state_fast_path_completes
                # (registered: up_fire_completions reads state, not pending).
                # Transfer the list reference + count, then allocate a fresh
                # pending buffer (avoids aliasing — fu_operand/ic_squash next
                # cycle write to the new pending list, not the committed state).
                s.state_fast_path_completes = s.pending_fast_path_completes
                s.state_fast_path_completes_count = (
                    s.pending_fast_path_completes_count
                )
                s.pending_fast_path_completes = [
                    None
                ] * s.cfg_max_fast_path_completes
                s.pending_fast_path_completes_count = 0
                # R15: Recycle state_complete_* slots fired by @update_once.
                # Clear BEFORE shifting so new completions can fill the slots.
                for fu in range(s.cfg_num_fus_int):
                    if s.pending_complete_fired_int[fu]:
                        s.state_complete_int[fu] = _make_empty_bundle()
                        s.pending_complete_fired_int[fu] = False
                for fu in range(s.cfg_num_fus_float):
                    if s.pending_complete_fired_float[fu]:
                        s.state_complete_float[fu] = _make_empty_bundle()
                        s.pending_complete_fired_float[fu] = False
                for fu in range(s.cfg_num_fus_branch):
                    if s.pending_complete_fired_branch[fu]:
                        s.state_complete_branch[fu] = _make_empty_bundle()
                        s.pending_complete_fired_branch[fu] = False
                for fu in range(s.cfg_num_fus_vector):
                    if s.pending_complete_fired_vector[fu]:
                        s.state_complete_vector[fu] = _make_empty_bundle()
                        s.pending_complete_fired_vector[fu] = False
                for fu in range(s.cfg_num_fus_mem):
                    if s.pending_complete_fired_mem[fu]:
                        s.state_complete_mem[fu] = _make_empty_bundle()
                        s.pending_complete_fired_mem[fu] = False

                # --- Int cluster shift ---
                # SWAP-FIX: use swap instead of assignment+clear to avoid
                # Python object aliasing (state_complete and pending_compute
                # pointing to the same FUCompleteBundle object).
                for fu in range(s.cfg_num_fus_int):
                    op_lat = s.cfg_fu_latency_int[fu]
                    if op_lat == 1:
                        # 1-cycle: swap pending_compute ↔ state_complete
                        if s.pending_compute_int[fu].valid:
                            (
                                s.state_complete_int[fu],
                                s.pending_compute_int[fu],
                            ) = (
                                s.pending_compute_int[fu],
                                s.state_complete_int[fu],
                            )
                    elif op_lat > 1:
                        tail = op_lat - 1
                        # 1. Shift stages forward (reverse to avoid cascade)
                        # R_FV02: range bound must be cfg_ constant; guard with if.
                        for stage in range(s.cfg_max_op_latency - 2, -1, -1):
                            if stage < tail:
                                (
                                    s.state_pipeline_int[fu][stage + 1],
                                    s.state_pipeline_int[fu][stage],
                                ) = (
                                    s.state_pipeline_int[fu][stage],
                                    s.state_pipeline_int[fu][stage + 1],
                                )
                        # 2. Insert pending_compute into stage 0
                        if s.pending_compute_int[fu].valid:
                            (
                                s.state_pipeline_int[fu][0],
                                s.pending_compute_int[fu],
                            ) = (
                                s.pending_compute_int[fu],
                                s.state_pipeline_int[fu][0],
                            )
                            s.state_in_flight_int[fu] += 1
                        # 3. Check tail AFTER shift (nominal latency: op_lat ticks)
                        if s.state_pipeline_int[fu][tail].valid:
                            (
                                s.state_complete_int[fu],
                                s.state_pipeline_int[fu][tail],
                            ) = (
                                s.state_pipeline_int[fu][tail],
                                s.state_complete_int[fu],
                            )
                            if s.state_in_flight_int[fu] > 0:
                                s.state_in_flight_int[fu] -= 1

                # --- Float cluster shift ---
                for fu in range(s.cfg_num_fus_float):
                    op_lat = s.cfg_fu_latency_float[fu]
                    if op_lat == 1:
                        if s.pending_compute_float[fu].valid:
                            (
                                s.state_complete_float[fu],
                                s.pending_compute_float[fu],
                            ) = (
                                s.pending_compute_float[fu],
                                s.state_complete_float[fu],
                            )
                    elif op_lat > 1:
                        tail = op_lat - 1
                        # 1. Shift stages forward (reverse to avoid cascade)
                        # R_FV02: range bound must be cfg_ constant; guard with if.
                        for stage in range(s.cfg_max_op_latency - 2, -1, -1):
                            if stage < tail:
                                (
                                    s.state_pipeline_float[fu][stage + 1],
                                    s.state_pipeline_float[fu][stage],
                                ) = (
                                    s.state_pipeline_float[fu][stage],
                                    s.state_pipeline_float[fu][stage + 1],
                                )
                        # 2. Insert pending_compute into stage 0
                        if s.pending_compute_float[fu].valid:
                            (
                                s.state_pipeline_float[fu][0],
                                s.pending_compute_float[fu],
                            ) = (
                                s.pending_compute_float[fu],
                                s.state_pipeline_float[fu][0],
                            )
                            s.state_in_flight_float[fu] += 1
                        # 3. Check tail AFTER shift (nominal latency: op_lat ticks)
                        if s.state_pipeline_float[fu][tail].valid:
                            (
                                s.state_complete_float[fu],
                                s.state_pipeline_float[fu][tail],
                            ) = (
                                s.state_pipeline_float[fu][tail],
                                s.state_complete_float[fu],
                            )
                            if s.state_in_flight_float[fu] > 0:
                                s.state_in_flight_float[fu] -= 1

                # --- Branch cluster shift ---
                for fu in range(s.cfg_num_fus_branch):
                    op_lat = s.cfg_fu_latency_branch[fu]
                    if op_lat == 1:
                        if s.pending_compute_branch[fu].valid:
                            (
                                s.state_complete_branch[fu],
                                s.pending_compute_branch[fu],
                            ) = (
                                s.pending_compute_branch[fu],
                                s.state_complete_branch[fu],
                            )
                    elif op_lat > 1:
                        tail = op_lat - 1
                        # 1. Shift stages forward (reverse to avoid cascade)
                        # R_FV02: range bound must be cfg_ constant; guard with if.
                        for stage in range(s.cfg_max_op_latency - 2, -1, -1):
                            if stage < tail:
                                (
                                    s.state_pipeline_branch[fu][stage + 1],
                                    s.state_pipeline_branch[fu][stage],
                                ) = (
                                    s.state_pipeline_branch[fu][stage],
                                    s.state_pipeline_branch[fu][stage + 1],
                                )
                        # 2. Insert pending_compute into stage 0
                        if s.pending_compute_branch[fu].valid:
                            (
                                s.state_pipeline_branch[fu][0],
                                s.pending_compute_branch[fu],
                            ) = (
                                s.pending_compute_branch[fu],
                                s.state_pipeline_branch[fu][0],
                            )
                            s.state_in_flight_branch[fu] += 1
                        # 3. Check tail AFTER shift (nominal latency: op_lat ticks)
                        if s.state_pipeline_branch[fu][tail].valid:
                            (
                                s.state_complete_branch[fu],
                                s.state_pipeline_branch[fu][tail],
                            ) = (
                                s.state_pipeline_branch[fu][tail],
                                s.state_complete_branch[fu],
                            )
                            if s.state_in_flight_branch[fu] > 0:
                                s.state_in_flight_branch[fu] -= 1

                # --- Vector cluster shift ---
                for fu in range(s.cfg_num_fus_vector):
                    op_lat = s.cfg_fu_latency_vector[fu]
                    if op_lat == 1:
                        if s.pending_compute_vector[fu].valid:
                            (
                                s.state_complete_vector[fu],
                                s.pending_compute_vector[fu],
                            ) = (
                                s.pending_compute_vector[fu],
                                s.state_complete_vector[fu],
                            )
                    elif op_lat > 1:
                        tail = op_lat - 1
                        # 1. Shift stages forward (reverse to avoid cascade)
                        # R_FV02: range bound must be cfg_ constant; guard with if.
                        for stage in range(s.cfg_max_op_latency - 2, -1, -1):
                            if stage < tail:
                                (
                                    s.state_pipeline_vector[fu][stage + 1],
                                    s.state_pipeline_vector[fu][stage],
                                ) = (
                                    s.state_pipeline_vector[fu][stage],
                                    s.state_pipeline_vector[fu][stage + 1],
                                )
                        # 2. Insert pending_compute into stage 0
                        if s.pending_compute_vector[fu].valid:
                            (
                                s.state_pipeline_vector[fu][0],
                                s.pending_compute_vector[fu],
                            ) = (
                                s.pending_compute_vector[fu],
                                s.state_pipeline_vector[fu][0],
                            )
                            s.state_in_flight_vector[fu] += 1
                        # 3. Check tail AFTER shift (nominal latency: op_lat ticks)
                        if s.state_pipeline_vector[fu][tail].valid:
                            (
                                s.state_complete_vector[fu],
                                s.state_pipeline_vector[fu][tail],
                            ) = (
                                s.state_pipeline_vector[fu][tail],
                                s.state_complete_vector[fu],
                            )
                            if s.state_in_flight_vector[fu] > 0:
                                s.state_in_flight_vector[fu] -= 1

                # --- Mem cluster shift ---
                for fu in range(s.cfg_num_fus_mem):
                    op_lat = s.cfg_fu_latency_mem[fu]
                    if op_lat == 1:
                        if s.pending_compute_mem[fu].valid:
                            (
                                s.state_complete_mem[fu],
                                s.pending_compute_mem[fu],
                            ) = (
                                s.pending_compute_mem[fu],
                                s.state_complete_mem[fu],
                            )
                    elif op_lat > 1:
                        tail = op_lat - 1
                        # 1. Shift stages forward (reverse to avoid cascade)
                        # R_FV02: range bound must be cfg_ constant; guard with if.
                        for stage in range(s.cfg_max_op_latency - 2, -1, -1):
                            if stage < tail:
                                (
                                    s.state_pipeline_mem[fu][stage + 1],
                                    s.state_pipeline_mem[fu][stage],
                                ) = (
                                    s.state_pipeline_mem[fu][stage],
                                    s.state_pipeline_mem[fu][stage + 1],
                                )
                        # 2. Insert pending_compute into stage 0
                        if s.pending_compute_mem[fu].valid:
                            (
                                s.state_pipeline_mem[fu][0],
                                s.pending_compute_mem[fu],
                            ) = (
                                s.pending_compute_mem[fu],
                                s.state_pipeline_mem[fu][0],
                            )
                            s.state_in_flight_mem[fu] += 1
                        # 3. Check tail AFTER shift (nominal latency: op_lat ticks)
                        if s.state_pipeline_mem[fu][tail].valid:
                            (
                                s.state_complete_mem[fu],
                                s.state_pipeline_mem[fu][tail],
                            ) = (
                                s.state_pipeline_mem[fu][tail],
                                s.state_complete_mem[fu],
                            )
                            if s.state_in_flight_mem[fu] > 0:
                                s.state_in_flight_mem[fu] -= 1

                # Advance round-robin pointers
                if s.cfg_num_fus_int > 0:
                    s.state_rr_ptr_int = (
                        s.state_rr_ptr_int + 1
                    ) % s.cfg_num_fus_int
                if s.cfg_num_fus_float > 0:
                    s.state_rr_ptr_float = (
                        s.state_rr_ptr_float + 1
                    ) % s.cfg_num_fus_float
                if s.cfg_num_fus_branch > 0:
                    s.state_rr_ptr_branch = (
                        s.state_rr_ptr_branch + 1
                    ) % s.cfg_num_fus_branch
                if s.cfg_num_fus_vector > 0:
                    s.state_rr_ptr_vector = (
                        s.state_rr_ptr_vector + 1
                    ) % s.cfg_num_fus_vector
                if s.cfg_num_fus_mem > 0:
                    s.state_rr_ptr_mem = (
                        s.state_rr_ptr_mem + 1
                    ) % s.cfg_num_fus_mem

        s.up_shift = up_shift

        # ic_drain CalleeIfcCL + fu_drained query REMOVED 2026-10-01
        # (dead-interface sweep): the IEW drain broadcast FSM had no live
        # trigger and no receiver ever read its flag. See
        # LSQ_Block_Spec.md §1.3 removal note.

    # ------------------------------------------------------------------
    # line_trace (debug aid — not part of spec)
    # ------------------------------------------------------------------
    def line_trace(s):
        return "FUPoolCL"
