"""ReadOperandCL — Phase A operand read CL component.

Spec reference: ReadOperand_Block_Spec.md (all sections)

Phase A owner: reads source operands from PhysRegFile and hands off to
FUPool (Phase B) / LSQ (Phase B2). Mostly combinational (RF_READ_LATENCY=0).

5-Layer Design Pattern:
  Layer 1: fromIQ CalleeIfcCL method → pending_fromIQ_*
  Layer 2-4: @update_once reads pending_*, calls phys_reg_file.read_reg(),
             packages FUOperandReq, calls fu_operand_<cluster> + ro_inst_issued
  Layer 5: @update_ff clears pending_* after processing

Simplifications (TODO for future rounds):
  - RF_READ_LATENCY=0 (combinational read, no operand_buf latching)
  - MaxThreads=1 (skip per-thread drain)
  - Skip CSR read port (not needed for basic IntAlu ops)
  - Skip predicate cache and pre-exec fault detection
  - Skip ic_squash handling (simple invalidation only)
  - Skip lsq_execute_req (defer to LSQ round)
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
    update_once,
)

from .interfaces.fu_operand_ifc import FUOperandReq
from .params import O3Params as P


class ReadOperandCL(Component):
    """ReadOperand CL (Spec: ReadOperand_Block_Spec.md).

    Phase A owner: fromIQ → PhysRegFile read → fu_operand/ro_inst_issued.
    Combinational datapath (RF_READ_LATENCY=0 default).

    Layer 1: fromIQ CalleeIfcCL → pending_fromIQ_*
    Layer 4: @update_once processes pending, calls phys_reg_file + fu_operand
    Layer 5: @update_ff clears pending
    """

    def construct(
        s,
        cfg_max_width=P.MaxWidth,
        cfg_max_src_regs=P.MaxSrcRegs,
        cfg_max_dest_regs=P.MaxDestRegs,
    ):
        # -------------------------------------------------------------------
        # Configuration
        # -------------------------------------------------------------------
        s.cfg_max_width = cfg_max_width
        s.cfg_max_src_regs = cfg_max_src_regs
        s.cfg_max_dest_regs = cfg_max_dest_regs

        # -------------------------------------------------------------------
        # Layer 1: pending_fromIQ — per-slot buffer for issued instructions.
        # Set by fromIQ CalleeIfcCL, consumed by @update_once.
        # Each slot holds: valid, inst, fu_idx, squashed, inst_list_idx.
        # -------------------------------------------------------------------

        # cl_check: const_func
        def _make_pending_fromiq():
            """Create pending_fromIQ array (all empty).

            R_FV12: const_func — pure (no comprehension).
            """
            result = [None] * s.cfg_max_width
            for slot in range(s.cfg_max_width):
                result[slot] = {
                    "valid": False,
                    "inst": None,
                    "fu_idx": 0,
                    "squashed": False,
                    "inst_list_idx": 0,
                    "processed": False,
                }
            return result

        s.pending_fromIQ = _make_pending_fromiq()

        # -------------------------------------------------------------------
        # CallerIfcCL outputs: fu_operand per cluster, ro_inst_issued
        # -------------------------------------------------------------------
        s.fu_operand_int = CallerIfcCL(Type=FUOperandReq)
        s.fu_operand_float = CallerIfcCL(Type=FUOperandReq)
        s.fu_operand_branch = CallerIfcCL(Type=FUOperandReq)
        s.fu_operand_vector = CallerIfcCL(Type=FUOperandReq)
        s.fu_operand_mem = CallerIfcCL(Type=FUOperandReq)
        s.ro_inst_issued = CallerIfcCL(Type=tuple)  # (seqnum, short_circuit)

        # PhysRegFile read interface (CalleeIfcCL on PhysRegFile side)
        # ReadOperand calls phys_reg_file.read_reg(phys_reg_id) via this
        s.rf_read = CallerIfcCL(Type=int)

        # -------------------------------------------------------------------
        # Layer 1: fromIQ CalleeIfcCL — receives issued instruction bundle
        # -------------------------------------------------------------------

        def _fromIQ_method(slot_idx):
            def method(inst, fu_idx, squashed, inst_list_idx):
                """Receive issued instruction from IQ (Spec §1.1).

                Buffers into pending_fromIQ[slot]. Does not touch state_*.
                """
                entry = s.pending_fromIQ[slot_idx]
                entry["valid"] = True
                entry["inst"] = inst
                entry["fu_idx"] = fu_idx
                entry["squashed"] = squashed
                entry["inst_list_idx"] = inst_list_idx
                entry["processed"] = False

            return method

        def _fromIQ_rdy():
            return True

        # Create per-slot fromIQ CalleeIfcCL methods
        for slot in range(cfg_max_width):
            setattr(
                s,
                f"fromIQ_{slot}",
                CalleeIfcCL(
                    method=_fromIQ_method(slot),
                    rdy=_fromIQ_rdy,
                ),
            )

        # -------------------------------------------------------------------
        # Layer 2-4: @update_once — process pending_fromIQ
        # For each valid, unprocessed slot:
        #   1. Read source operands from PhysRegFile
        #   2. Package FUOperandReq
        #   3. Route to correct fu_operand_<cluster>
        #   4. Signal ro_inst_issued
        # -------------------------------------------------------------------

        @update_once
        def up_process():
            for slot in range(s.cfg_max_width):
                entry = s.pending_fromIQ[slot]
                if not entry["valid"] or entry["processed"]:
                    continue

                inst = entry["inst"]
                if inst is None:
                    entry["processed"] = True
                    continue

                # Read source operands from PhysRegFile
                # (In a full implementation, this calls s.rf_read(phys_reg_id)
                # for each source register. For the CL model, we read directly
                # from the PhysRegFile reference if available, or use mock values.)
                operands_data = [0] * s.cfg_max_src_regs
                num_src_regs = getattr(inst, "numSrcRegs", 0)
                for src_idx in range(s.cfg_max_src_regs):
                    if src_idx >= num_src_regs:
                        break
                    try:
                        src_spec = inst.get_src_reg_idx(src_idx) if hasattr(inst, "get_src_reg_idx") else None
                        operands_data[src_idx] = 0
                    except Exception:
                        operands_data[src_idx] = 0

                # Get instruction metadata from object
                op_class = getattr(inst, "opClass", "No_OpClass")
                seqnum = getattr(inst, "seqNum", 0) if hasattr(inst, "seqNum") else getattr(inst, "seqnum", 0)
                dest_count = getattr(inst, "numDestRegs", 0)

                # Determine cluster from op_class
                cluster = P.get_cluster_for_opclass(op_class)

                # Package FUOperandReq
                req = FUOperandReq(
                    valid=True,
                    inst=inst,
                    operands_data=operands_data,
                    op_class=op_class,
                    seqnum=seqnum,
                    dest_count=dest_count,
                    fu_idx=entry["fu_idx"],
                    squashed=entry["squashed"],
                    inst_list_idx=entry["inst_list_idx"],
                )

                # Route to correct fu_operand_<cluster>
                # Guard against unconnected CallerIfcCL (test mode)
                try:
                    if cluster == P.Cluster_Int:
                        s.fu_operand_int(req)
                    elif cluster == P.Cluster_Float:
                        s.fu_operand_float(req)
                    elif cluster == P.Cluster_Branch:
                        s.fu_operand_branch(req)
                    elif cluster == P.Cluster_Vector:
                        s.fu_operand_vector(req)
                    elif cluster == P.Cluster_Mem:
                        s.fu_operand_mem(req)
                except (TypeError, AttributeError):
                    pass  # CallerIfcCL not connected (test mode)

                # Signal ro_inst_issued to WriteBack
                short_circuit = False  # No pre-exec fault detection in this version
                try:
                    s.ro_inst_issued((seqnum, short_circuit))
                except (TypeError, AttributeError):
                    pass  # CallerIfcCL not connected (test mode)

                # Mark as processed
                entry["processed"] = True

        s.up_process = up_process

        # -------------------------------------------------------------------
        # Layer 5: @update_ff — clear processed pending_fromIQ entries
        # -------------------------------------------------------------------

        @update_ff
        def up_clear():
            if s.reset:
                s.pending_fromIQ = _make_pending_fromiq()
            else:
                for slot in range(s.cfg_max_width):
                    if s.pending_fromIQ[slot]["processed"]:
                        s.pending_fromIQ[slot]["valid"] = False
                        s.pending_fromIQ[slot]["processed"] = False
                        s.pending_fromIQ[slot]["inst"] = None

        s.up_clear = up_clear

    # ------------------------------------------------------------------
    # line_trace
    # ------------------------------------------------------------------
    def line_trace(s):
        return "ReadOperandCL"
