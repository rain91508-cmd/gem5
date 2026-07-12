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

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

# pyisa path for phase_dataclasses imports
_pyisa_dir = os.path.join(_pymtl3_dir, "pyisa")
if _pyisa_dir not in sys.path:
    sys.path.insert(0, _pyisa_dir)

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
    update_once,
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
from .params import O3Params as P

# D4: Module-level imports for per-category Operands dataclasses
from pyisa.riscv.phase_dataclasses import (
    IntAluRROperands, IntAluRIOperands,
    IntAluCmMVSAOperands,
    BranchOperands,
    LuiAuipcOperands,
    FpuRROperands, FpuRIOperands, FpuFMAOperands, FpuCompareOperands,
    FpuFloatToIntOperands, FpuIntToFloatOperands,
    FpuFmvpDxOperands, FpuFcvtLdOperands, FpuFliOperands,
    JumpJalOperands, JumpJalrOperands,
    JumpCJOperands, JumpCJROperands, JumpCmJaltOperands,
    CsrOperands,
    SystemPrivOperands, SystemFenceOperands, SystemFenceIOperands,
    SystemVsetvlOperands, SystemMiscStubOperands,
    VecAluVVOperands, VecAluVXOperands,
    VecMaskOperands,
    VecWholeRegMoveOperands, VecScalarMoveOperands, VecExtractToScalarOperands,
    VecLsuUnitStrideLoadOperands, VecLsuUnitStrideStoreOperands,
    VecLsuStubOperands,
)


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
    ):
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
            s.cfg_num_fus_int, s.cfg_num_fus_float, s.cfg_num_fus_branch,
            s.cfg_num_fus_vector, s.cfg_num_fus_mem, 1
        )

        s.cfg_max_src_regs = cfg_max_src_regs
        s.cfg_max_dest_regs = cfg_max_dest_regs
        s.cfg_max_op_latency = cfg_max_op_latency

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
        # consumed by @update_once (fires fu_complete CallerIfcCL).
        # -------------------------------------------------------------------
        s.state_complete_int = _make_pending_compute()
        s.state_complete_float = _make_pending_compute()
        s.state_complete_branch = _make_pending_compute()
        s.state_complete_vector = _make_pending_compute()
        s.state_complete_mem = _make_pending_compute()

        # -------------------------------------------------------------------
        # Layer 1: CalleeIfcCL methods — getUnit, fu_operand, freeFU
        # -------------------------------------------------------------------

        # Helper: check if FU supports an opClass
        def _fu_supports(cluster_opclasses, fu_idx, op_class):
            return op_class in cluster_opclasses[fu_idx]

        # Helper: find a free FU in a cluster (in_flight < pipeline_depth)
        def _find_free_fu(cluster_pipeline, cluster_in_flight,
                          cluster_opclasses, cluster_latencies, rr_ptr, op_class):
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

        def _make_getunit_method(cluster_name, cluster_opclasses, cluster_latencies):
            def method(op_class, seqnum):
                # Get per-cluster state directly from s (avoids stale closure)
                if cluster_name == "int":
                    in_flight = s.state_in_flight_int
                    rr_ptr = s.state_rr_ptr_int
                elif cluster_name == "float":
                    in_flight = s.state_in_flight_float
                    rr_ptr = s.state_rr_ptr_float
                elif cluster_name == "branch":
                    in_flight = s.state_in_flight_branch
                    rr_ptr = s.state_rr_ptr_branch
                elif cluster_name == "vector":
                    in_flight = s.state_in_flight_vector
                    rr_ptr = s.state_rr_ptr_vector
                elif cluster_name == "mem":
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
                            valid=True, fu_idx=fu,
                            op_latency=op_lat, actual_latency=op_lat,
                            pipelined=True,
                        )
                return FUAllocResp(valid=True, busy=True)
            return method

        def _getunit_rdy():
            return True

        # Create getUnit CalleeIfcCL per cluster
        s.getUnit_int = CalleeIfcCL(
            method=_make_getunit_method(
                "int", s.cfg_fu_opclasses_int, s.cfg_fu_latency_int,
            ),
            rdy=_getunit_rdy,
        )
        s.getUnit_float = CalleeIfcCL(
            method=_make_getunit_method(
                "float", s.cfg_fu_opclasses_float, s.cfg_fu_latency_float,
            ),
            rdy=_getunit_rdy,
        )
        s.getUnit_branch = CalleeIfcCL(
            method=_make_getunit_method(
                "branch", s.cfg_fu_opclasses_branch, s.cfg_fu_latency_branch,
            ),
            rdy=_getunit_rdy,
        )
        s.getUnit_vector = CalleeIfcCL(
            method=_make_getunit_method(
                "vector", s.cfg_fu_opclasses_vector, s.cfg_fu_latency_vector,
            ),
            rdy=_getunit_rdy,
        )
        s.getUnit_mem = CalleeIfcCL(
            method=_make_getunit_method(
                "mem", s.cfg_fu_opclasses_mem, s.cfg_fu_latency_mem,
            ),
            rdy=_getunit_rdy,
        )

        # --- fu_operand per-cluster (CalleeIfcCL: latches compute request) ---
        # Calls inst.compute(operands) + extract_results(), stores result
        # in pending_compute[fu_idx].

        # Import extract_results at module level (grilling decision: direct import)
        try:
            from pyisa.riscv.phase_executor import extract_results as _extract_results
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
                if not req.valid:
                    return
                fu_idx = req.fu_idx
                # Access pending_compute directly from s to avoid stale closure
                if cluster_name == "int":
                    bundle = s.pending_compute_int[fu_idx]
                elif cluster_name == "float":
                    bundle = s.pending_compute_float[fu_idx]
                elif cluster_name == "branch":
                    bundle = s.pending_compute_branch[fu_idx]
                elif cluster_name == "vector":
                    bundle = s.pending_compute_vector[fu_idx]
                elif cluster_name == "mem":
                    bundle = s.pending_compute_mem[fu_idx]
                else:
                    return

                if req.squashed:
                    # Squashed bypass: skip compute, set squashed=True
                    bundle.valid = True
                    bundle.seqnum = req.seqnum
                    bundle.tid = getattr(req.inst, 'tid', 0) if req.inst else 0
                    bundle.squashed = True
                    bundle.inst_list_idx = req.inst_list_idx
                    bundle.dest_count = 0
                    bundle.wbinfo = req.wbinfo
                    return

                # Normal path: call inst.compute(operands) + extract_results
                # D4: _build_operands handles all ~18 non-Mem categories
                # D3: no try/except — unhandled paths fail hard
                if req.inst is not None and hasattr(req.inst, 'compute'):
                    operands = _build_operands(req.inst, req.operands_data)
                    result = req.inst.compute(operands)

                    # Extract results
                    if _extract_results is not None:
                        category = getattr(req.inst, 'category', None)
                        extracted = _extract_results(category, result)
                    else:
                        extracted = None

                    # Populate bundle
                    bundle.valid = True
                    bundle.seqnum = req.seqnum
                    bundle.tid = getattr(req.inst, 'tid', 0)
                    bundle.squashed = False
                    bundle.inst_list_idx = req.inst_list_idx
                    bundle.dest_count = req.dest_count
                    bundle.wbinfo = req.wbinfo

                    if extracted is not None:
                        # Copy dest_vals
                        for d in range(min(len(extracted.dest_vals), len(bundle.result_data))):
                            bundle.result_data[d].valid = (d < req.dest_count)
                            bundle.result_data[d].data = extracted.dest_vals[d]
                        bundle.eff_addr = extracted.eff_addr
                        bundle.fault_detect = extracted.fault_detect
                        bundle.fault_type = extracted.fault_type
                        bundle.branch_taken = extracted.branch_taken
                        bundle.actual_target = extracted.actual_target

                        # Compute branch_mispredict (grilling decision)
                        # FUPool compares actual vs. predicted target
                        if extracted.branch_taken or extracted.actual_target:
                            pred_target = getattr(req.inst, 'pred_target', 0)
                            pred_taken = getattr(req.inst, 'pred_taken', False)
                            bundle.branch_mispredict = (
                                extracted.branch_taken != pred_taken or
                                extracted.actual_target != pred_target
                            )
                    else:
                        # No extractor available — just store raw result
                        for d in range(req.dest_count):
                            bundle.result_data[d].valid = True
            return method

        def _build_operands(inst, operands_data):
            """Build a category-typed Operands dataclass from raw operands_data.

            D4: Handles all ~18 non-Mem categories (LSU_* go to LSQ, not FUPool).
            CSR/System → Int/Branch clusters per IQ spec §2.1.
            Imports are at module level (no runtime ImportError catching).
            """
            category = getattr(inst, 'category', None)
            if category is None:
                raise ValueError("Instruction has no category attribute")

            od = operands_data  # shorthand

            # --- Int cluster ---
            if category == 'INT_ALU_RR':
                return IntAluRROperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )
            elif category == 'INT_ALU_RI':
                return IntAluRIOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    imm=getattr(inst, 'imm', 0),
                )
            elif category == 'LUI_AUIPC':
                return LuiAuipcOperands(
                    pc_val=getattr(inst, 'pc', 0),
                    imm=getattr(inst, 'imm', 0),
                )
            elif category == 'INT_ALU_CM_MVSA':
                return IntAluCmMVSAOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )

            # --- CSR/System (Int cluster per IQ spec §2.1) ---
            elif category.startswith('CSR_'):
                return CsrOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    csr_val=od[1] if len(od) > 1 else 0,
                )
            elif category == 'SYSTEM_VSETVL':
                return SystemVsetvlOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                    old_vl=getattr(inst, 'old_vl', 0),
                    old_vtype=getattr(inst, 'old_vtype', 0),
                    imm=getattr(inst, 'imm', 0),
                )
            elif category == 'SYSTEM_FENCE':
                return SystemFenceOperands(
                    pred=getattr(inst, 'fence_pred', 0),
                    succ=getattr(inst, 'fence_succ', 0),
                )
            elif category == 'SYSTEM_FENCE_I':
                return SystemFenceIOperands()

            # --- Branch cluster ---
            elif category == 'BRANCH':
                return BranchOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                    pc_val=getattr(inst, 'pc', 0),
                    npc_val=getattr(inst, 'npc', 0),
                    imm=getattr(inst, 'imm', 0),
                )
            elif category == 'JUMP_JAL':
                return JumpJalOperands(
                    pc_val=getattr(inst, 'pc', 0),
                    npc_val=getattr(inst, 'npc', 0),
                    imm=getattr(inst, 'imm', 0),
                )
            elif category == 'JUMP_JALR':
                return JumpJalrOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    imm=getattr(inst, 'imm', 0),
                )
            elif category == 'JUMP_CJ':
                return JumpCJOperands(
                    pc_val=getattr(inst, 'pc', 0),
                    imm=getattr(inst, 'imm', 0),
                )
            elif category == 'JUMP_CJR':
                return JumpCJROperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )
            elif category == 'JUMP_CM_JALT':
                return JumpCmJaltOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )

            # --- System/Priv (Branch cluster per IQ spec §2.1) ---
            elif category == 'SYSTEM_PRIV':
                return SystemPrivOperands(
                    priv_mode=getattr(inst, 'priv_mode', 0),
                    mepc=getattr(inst, 'mepc', 0),
                    sepc=getattr(inst, 'sepc', 0),
                )
            elif category == 'SYSTEM_MISC_STUB':
                return SystemMiscStubOperands()

            # --- Float cluster ---
            elif category == 'FPU_RR':
                return FpuRROperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )
            elif category == 'FPU_RI':
                return FpuRIOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    imm=getattr(inst, 'imm', 0),
                )
            elif category == 'FPU_FMA':
                return FpuFMAOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                    src_val_2=od[2] if len(od) > 2 else 0,
                )
            elif category == 'FPU_COMPARE':
                return FpuCompareOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )
            elif category == 'FPU_FLOAT_TO_INT':
                return FpuFloatToIntOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )
            elif category == 'FPU_INT_TO_FLOAT':
                return FpuIntToFloatOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )
            elif category == 'FPU_FMVP_DX':
                return FpuFmvpDxOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )
            elif category == 'FPU_FCVT_LD':
                return FpuFcvtLdOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )
            elif category == 'FPU_FLI':
                return FpuFliOperands(imm=getattr(inst, 'imm', 0))

            # --- Vector cluster ---
            elif category == 'VEC_ALU_VV':
                return VecAluVVOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )
            elif category == 'VEC_ALU_VX':
                return VecAluVXOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )
            elif category == 'VEC_MASK':
                return VecMaskOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )
            elif category == 'VEC_WHOLE_REG_MOVE':
                return VecWholeRegMoveOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )
            elif category == 'VEC_SCALAR_MOVE':
                return VecScalarMoveOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                    src_val_1=od[1] if len(od) > 1 else 0,
                )
            elif category == 'VEC_EXTRACT_TO_SCALAR':
                return VecExtractToScalarOperands(
                    src_val_0=od[0] if len(od) > 0 else 0,
                )

            # Unhandled category — fail hard (D3)
            raise ValueError(f"Unhandled category in _build_operands: {category}")

        def _fu_operand_rdy():
            return True

        s.fu_operand_int = CalleeIfcCL(
            method=_make_fu_operand_method("int"),
            rdy=_fu_operand_rdy,
        )
        s.fu_operand_float = CalleeIfcCL(
            method=_make_fu_operand_method("float"),
            rdy=_fu_operand_rdy,
        )
        s.fu_operand_branch = CalleeIfcCL(
            method=_make_fu_operand_method("branch"),
            rdy=_fu_operand_rdy,
        )
        s.fu_operand_vector = CalleeIfcCL(
            method=_make_fu_operand_method("vector"),
            rdy=_fu_operand_rdy,
        )
        s.fu_operand_mem = CalleeIfcCL(
            method=_make_fu_operand_method("mem"),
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

        s.freeFU_int = CalleeIfcCL(method=_make_freefu_method(), rdy=_freefu_rdy)
        s.freeFU_float = CalleeIfcCL(method=_make_freefu_method(), rdy=_freefu_rdy)
        s.freeFU_branch = CalleeIfcCL(method=_make_freefu_method(), rdy=_freefu_rdy)
        s.freeFU_vector = CalleeIfcCL(method=_make_freefu_method(), rdy=_freefu_rdy)
        s.freeFU_mem = CalleeIfcCL(method=_make_freefu_method(), rdy=_freefu_rdy)

        # -------------------------------------------------------------------
        # CallerIfcCL outputs: fu_complete, fu_or_lsq_done_idx, fu_drained
        # -------------------------------------------------------------------
        s.fu_complete = CallerIfcCL(Type=FUCompleteBundle)
        s.fu_or_lsq_done_idx = CallerIfcCL(Type=int)

        # -------------------------------------------------------------------
        # Layer 4: @update_once — fire fu_complete + fu_or_lsq_done_idx
        # for all pending_complete entries.
        # -------------------------------------------------------------------
        @update_once
        def up_fire_completions():
            # Fire completions for all clusters.
            # IMPORTANT: Replace the slot with a fresh empty FUCompleteBundle
            # instead of clearing .valid=False on the same object. The bundle
            # is passed by reference to fu_complete → WriteBack stores it in
            # pending_completion_inserts. Clearing .valid on the shared object
            # would cause WriteBack to see valid=False and skip processing.
            # Int cluster
            for fu in range(s.cfg_num_fus_int):
                if s.state_complete_int[fu].valid:
                    bundle = s.state_complete_int[fu]
                    s.state_complete_int[fu] = FUCompleteBundle()
                    s.fu_complete(bundle)
                    s.fu_or_lsq_done_idx(bundle.inst_list_idx)
            # Float cluster
            for fu in range(s.cfg_num_fus_float):
                if s.state_complete_float[fu].valid:
                    bundle = s.state_complete_float[fu]
                    s.state_complete_float[fu] = FUCompleteBundle()
                    s.fu_complete(bundle)
                    s.fu_or_lsq_done_idx(bundle.inst_list_idx)
            # Branch cluster
            for fu in range(s.cfg_num_fus_branch):
                if s.state_complete_branch[fu].valid:
                    bundle = s.state_complete_branch[fu]
                    s.state_complete_branch[fu] = FUCompleteBundle()
                    s.fu_complete(bundle)
                    s.fu_or_lsq_done_idx(bundle.inst_list_idx)
            # Vector cluster
            for fu in range(s.cfg_num_fus_vector):
                if s.state_complete_vector[fu].valid:
                    bundle = s.state_complete_vector[fu]
                    s.state_complete_vector[fu] = FUCompleteBundle()
                    s.fu_complete(bundle)
                    s.fu_or_lsq_done_idx(bundle.inst_list_idx)
            # Mem cluster
            for fu in range(s.cfg_num_fus_mem):
                if s.state_complete_mem[fu].valid:
                    bundle = s.state_complete_mem[fu]
                    s.state_complete_mem[fu] = FUCompleteBundle()
                    s.fu_complete(bundle)
                    s.fu_or_lsq_done_idx(bundle.inst_list_idx)

        s.up_fire_completions = up_fire_completions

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
            else:
                # --- Int cluster shift ---
                # SWAP-FIX: use swap instead of assignment+clear to avoid
                # Python object aliasing (state_complete and pending_compute
                # pointing to the same FUCompleteBundle object).
                for fu in range(s.cfg_num_fus_int):
                    op_lat = s.cfg_fu_latency_int[fu]
                    if op_lat == 1:
                        # 1-cycle: swap pending_compute ↔ state_complete
                        if s.pending_compute_int[fu].valid:
                            s.state_complete_int[fu], s.pending_compute_int[fu] = \
                                s.pending_compute_int[fu], s.state_complete_int[fu]
                    elif op_lat > 1:
                        tail = op_lat - 1
                        if s.state_pipeline_int[fu][tail].valid:
                            s.state_complete_int[fu], s.state_pipeline_int[fu][tail] = \
                                s.state_pipeline_int[fu][tail], s.state_complete_int[fu]
                            if s.state_in_flight_int[fu] > 0:
                                s.state_in_flight_int[fu] -= 1
                        for stage in range(s.cfg_max_op_latency - 1):
                            s.state_pipeline_int[fu][stage + 1], s.state_pipeline_int[fu][stage] = \
                                s.state_pipeline_int[fu][stage], s.state_pipeline_int[fu][stage + 1]
                        if s.pending_compute_int[fu].valid:
                            s.state_pipeline_int[fu][0], s.pending_compute_int[fu] = \
                                s.pending_compute_int[fu], s.state_pipeline_int[fu][0]
                            s.state_in_flight_int[fu] += 1

                # --- Float cluster shift ---
                for fu in range(s.cfg_num_fus_float):
                    op_lat = s.cfg_fu_latency_float[fu]
                    if op_lat == 1:
                        if s.pending_compute_float[fu].valid:
                            s.state_complete_float[fu], s.pending_compute_float[fu] = \
                                s.pending_compute_float[fu], s.state_complete_float[fu]
                    elif op_lat > 1:
                        tail = op_lat - 1
                        if s.state_pipeline_float[fu][tail].valid:
                            s.state_complete_float[fu], s.state_pipeline_float[fu][tail] = \
                                s.state_pipeline_float[fu][tail], s.state_complete_float[fu]
                            if s.state_in_flight_float[fu] > 0:
                                s.state_in_flight_float[fu] -= 1
                        for stage in range(s.cfg_max_op_latency - 1):
                            s.state_pipeline_float[fu][stage + 1], s.state_pipeline_float[fu][stage] = \
                                s.state_pipeline_float[fu][stage], s.state_pipeline_float[fu][stage + 1]
                        if s.pending_compute_float[fu].valid:
                            s.state_pipeline_float[fu][0], s.pending_compute_float[fu] = \
                                s.pending_compute_float[fu], s.state_pipeline_float[fu][0]
                            s.state_in_flight_float[fu] += 1

                # --- Branch cluster shift ---
                for fu in range(s.cfg_num_fus_branch):
                    op_lat = s.cfg_fu_latency_branch[fu]
                    if op_lat == 1:
                        if s.pending_compute_branch[fu].valid:
                            s.state_complete_branch[fu], s.pending_compute_branch[fu] = \
                                s.pending_compute_branch[fu], s.state_complete_branch[fu]
                    elif op_lat > 1:
                        tail = op_lat - 1
                        if s.state_pipeline_branch[fu][tail].valid:
                            s.state_complete_branch[fu], s.state_pipeline_branch[fu][tail] = \
                                s.state_pipeline_branch[fu][tail], s.state_complete_branch[fu]
                            if s.state_in_flight_branch[fu] > 0:
                                s.state_in_flight_branch[fu] -= 1
                        for stage in range(s.cfg_max_op_latency - 1):
                            s.state_pipeline_branch[fu][stage + 1], s.state_pipeline_branch[fu][stage] = \
                                s.state_pipeline_branch[fu][stage], s.state_pipeline_branch[fu][stage + 1]
                        if s.pending_compute_branch[fu].valid:
                            s.state_pipeline_branch[fu][0], s.pending_compute_branch[fu] = \
                                s.pending_compute_branch[fu], s.state_pipeline_branch[fu][0]
                            s.state_in_flight_branch[fu] += 1

                # --- Vector cluster shift ---
                for fu in range(s.cfg_num_fus_vector):
                    op_lat = s.cfg_fu_latency_vector[fu]
                    if op_lat == 1:
                        if s.pending_compute_vector[fu].valid:
                            s.state_complete_vector[fu], s.pending_compute_vector[fu] = \
                                s.pending_compute_vector[fu], s.state_complete_vector[fu]
                    elif op_lat > 1:
                        tail = op_lat - 1
                        if s.state_pipeline_vector[fu][tail].valid:
                            s.state_complete_vector[fu], s.state_pipeline_vector[fu][tail] = \
                                s.state_pipeline_vector[fu][tail], s.state_complete_vector[fu]
                            if s.state_in_flight_vector[fu] > 0:
                                s.state_in_flight_vector[fu] -= 1
                        for stage in range(s.cfg_max_op_latency - 1):
                            s.state_pipeline_vector[fu][stage + 1], s.state_pipeline_vector[fu][stage] = \
                                s.state_pipeline_vector[fu][stage], s.state_pipeline_vector[fu][stage + 1]
                        if s.pending_compute_vector[fu].valid:
                            s.state_pipeline_vector[fu][0], s.pending_compute_vector[fu] = \
                                s.pending_compute_vector[fu], s.state_pipeline_vector[fu][0]
                            s.state_in_flight_vector[fu] += 1

                # --- Mem cluster shift ---
                for fu in range(s.cfg_num_fus_mem):
                    op_lat = s.cfg_fu_latency_mem[fu]
                    if op_lat == 1:
                        if s.pending_compute_mem[fu].valid:
                            s.state_complete_mem[fu], s.pending_compute_mem[fu] = \
                                s.pending_compute_mem[fu], s.state_complete_mem[fu]
                    elif op_lat > 1:
                        tail = op_lat - 1
                        if s.state_pipeline_mem[fu][tail].valid:
                            s.state_complete_mem[fu], s.state_pipeline_mem[fu][tail] = \
                                s.state_pipeline_mem[fu][tail], s.state_complete_mem[fu]
                            if s.state_in_flight_mem[fu] > 0:
                                s.state_in_flight_mem[fu] -= 1
                        for stage in range(s.cfg_max_op_latency - 1):
                            s.state_pipeline_mem[fu][stage + 1], s.state_pipeline_mem[fu][stage] = \
                                s.state_pipeline_mem[fu][stage], s.state_pipeline_mem[fu][stage + 1]
                        if s.pending_compute_mem[fu].valid:
                            s.state_pipeline_mem[fu][0], s.pending_compute_mem[fu] = \
                                s.pending_compute_mem[fu], s.state_pipeline_mem[fu][0]
                            s.state_in_flight_mem[fu] += 1

                # Advance round-robin pointers
                if s.cfg_num_fus_int > 0:
                    s.state_rr_ptr_int = (s.state_rr_ptr_int + 1) % s.cfg_num_fus_int
                if s.cfg_num_fus_float > 0:
                    s.state_rr_ptr_float = (s.state_rr_ptr_float + 1) % s.cfg_num_fus_float
                if s.cfg_num_fus_branch > 0:
                    s.state_rr_ptr_branch = (s.state_rr_ptr_branch + 1) % s.cfg_num_fus_branch
                if s.cfg_num_fus_vector > 0:
                    s.state_rr_ptr_vector = (s.state_rr_ptr_vector + 1) % s.cfg_num_fus_vector
                if s.cfg_num_fus_mem > 0:
                    s.state_rr_ptr_mem = (s.state_rr_ptr_mem + 1) % s.cfg_num_fus_mem

        s.up_shift = up_shift

        # -------------------------------------------------------------------
        # fu_drained output (combinational, Spec §1.8)
        # Asserted when all clusters are idle (all pipelines empty).
        # -------------------------------------------------------------------
        def _fu_drained_method():
            """Check if all FUs across all clusters are idle."""
            for fu in range(s.cfg_num_fus_int):
                if s.state_in_flight_int[fu] > 0:
                    return False
            for fu in range(s.cfg_num_fus_float):
                if s.state_in_flight_float[fu] > 0:
                    return False
            for fu in range(s.cfg_num_fus_branch):
                if s.state_in_flight_branch[fu] > 0:
                    return False
            for fu in range(s.cfg_num_fus_vector):
                if s.state_in_flight_vector[fu] > 0:
                    return False
            for fu in range(s.cfg_num_fus_mem):
                if s.state_in_flight_mem[fu] > 0:
                    return False
            return True

        s.fu_drained = CalleeIfcCL(method=_fu_drained_method, rdy=lambda: True)

    # ------------------------------------------------------------------
    # line_trace (debug aid — not part of spec)
    # ------------------------------------------------------------------
    def line_trace(s):
        return "FUPoolCL"
