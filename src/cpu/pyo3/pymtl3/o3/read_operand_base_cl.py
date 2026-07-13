"""ReadOperandBaseCL — Base ReadOperand logic (2026-07-09, Round 8b).

Handles: receive fromIQ → read PhysRegFile → build operands + WBInfo →
handoff to FUPool via fu_operand CallerIfcCL.

Subclasses (ReadOperandIntCL, etc.) instantiate with cluster-specific params.
ReadOperandMemCL overrides handoff routing for STA/STD/LDA.
"""

import os, sys
_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL, CallerIfcCL, Component, M, U, update_ff, update_once,
)
from .interfaces.fu_operand_ifc import FUOperandReq
from .interfaces.fu_complete_ifc import WBInfo, FUCompleteBundle
from .params import O3Params as P


class ReadOperandBaseCL(Component):
    """Base ReadOperand: Phase A operand read + handoff.

    Subclasses should call construct() and then wire cluster-specific
    interfaces. The base class provides:
      - fromIQ CalleeIfcCL (receive IQIssueReq)
      - rf_read CallerIfcCL (read PhysRegFile)
      - fu_operand CallerIfcCL (handoff to FUPool)
      - ro_inst_issued CallerIfcCL (notify WriteBack)
      - direct_complete CallerIfcCL (short-circuit)
      - @update_once: process pending_fromiq → rf_read → handoff
    """

    def construct(
        s,
        cfg_max_src_regs=P.MaxSrcRegs,
        cfg_max_dest_regs=P.MaxDestRegs,
    ):
        s.cfg_max_src_regs = cfg_max_src_regs
        s.cfg_max_dest_regs = cfg_max_dest_regs

        # --- State ---
        s.pending_fromiq = None  # IQIssueReq or None

        # --- CallerIfcCL outputs (wired by parent) ---
        s.rf_read = CallerIfcCL(Type=object)      # returns int value
        s.fu_operand = CallerIfcCL(Type=object)    # FUOperandReq
        s.ro_inst_issued = CallerIfcCL(Type=tuple) # (seqnum, tid) → WriteBack
        s.direct_complete = CallerIfcCL(Type=object)  # FUCompleteBundle → WriteBack

        # --- Layer 1: fromIQ CalleeIfcCL ---
        def _fromiq_method(req):
            s.pending_fromiq = req

        def _fromiq_rdy():
            return s.pending_fromiq is None

        s.fromIQ = CalleeIfcCL(method=_fromiq_method, rdy=_fromiq_rdy)

        # --- Routing hook (overridden by ReadOperandMemCL for STA/STD/LDA) ---
        def _route_handoff(req, wbinfo, operands):
            """Default: always route to fu_operand. Returns True.

            ReadOperandMemCL overrides this to route STD micro-ops to the
            LSQ via a G5 plain callable, returning False to suppress
            fu_operand.
            """
            return True

        s._route_handoff = _route_handoff

        # --- Layer 2-4: @update_once ---
        @update_once
        def up_process():
            if s.pending_fromiq is None:
                return
            req = s.pending_fromiq
            inst = req.inst

            # Read source operands from PhysRegFile
            operands = []
            for s_idx in range(inst.numSrcRegs if inst else 0):
                val = s.rf_read(inst.phys_src_reg[s_idx])
                operands.append(val)

            # Build WBInfo from Instruction object (D1)
            wbinfo = WBInfo(
                dest_phys_reg=[
                    inst.phys_dest_reg[d].flat_index
                    for d in range(inst.numDestRegs if inst else 0)
                ],
            )
            # Populate CSR/flags fields from instruction object
            if inst:
                wbinfo.csr_num = getattr(inst, 'csr_num', 0)
                wbinfo.csr_write_valid = getattr(inst, 'csr_write_valid', False)
                wbinfo.flags = getattr(inst, 'flags', 0)

            # Notify WriteBack
            s.ro_inst_issued(inst.seqnum, inst.tid)

            # direct_complete: short-circuit for NoNeedFU / pre-exec fault /
            # predicate-false (bypasses FUPool compute).
            # NOT for squashed instructions (those go through FUPool with
            # squashed=True per the lazy squash design).
            fu_idx = req.fu_idx
            fault = getattr(inst, 'fault', None) if inst else None
            predicate = (
                inst.readPredicate()
                if inst and hasattr(inst, 'readPredicate')
                else True
            )

            if fu_idx == P.NoNeedFU or (fault is not None) or (not predicate):
                # Short-circuit: fire direct_complete instead of fu_operand
                bundle = FUCompleteBundle(
                    valid=True,
                    seqnum=inst.seqnum if inst else 0,
                    tid=inst.tid if inst else 0,
                    dest_count=inst.numDestRegs if inst else 0,
                    wbinfo=wbinfo,
                    fault_detect=(fault is not None),
                    fault_type=fault if fault is not None else 0,
                )
                s.direct_complete(bundle)
                s.pending_fromiq = None
                return

            # Handoff: ask routing hook whether to send to fu_operand.
            # ReadOperandMemCL overrides _route_handoff to intercept STD
            # and route to LSQ execute_store_data instead.
            if s._route_handoff(req, wbinfo, operands):
                fu_req = FUOperandReq(
                    valid=True,
                    inst=inst,
                    operands_data=operands,
                    op_class=inst.op_class if inst else "No_OpClass",
                    seqnum=inst.seqnum if inst else 0,
                    dest_count=inst.numDestRegs if inst else 0,
                    fu_idx=req.fu_idx,
                    squashed=req.squashed,
                    inst_list_idx=0,  # ADR 0028: eliminated, placeholder
                    uop_type=req.uop_type,      # ADR 0030
                    lq_idx=req.lq_idx,           # ADR 0030
                    sq_idx=req.sq_idx,           # ADR 0030
                    wbinfo=wbinfo,
                )
                s.fu_operand(fu_req)

            s.pending_fromiq = None

        s.up_process = up_process

        # --- Constraints ---
        s.add_constraints(
            M(s.fromIQ) < U(up_process),
            M(s.fromIQ.rdy) < U(up_process),
        )
