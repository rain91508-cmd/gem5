"""ReadOperandMemCL — Memory cluster operand read (2026-07-09, Round 8b).

Overrides base class handoff for STA/STD/LDA routing:
  - STA → fu_operand (Mem FUPool's AddressCalcFU) for eff_addr computation
  - STD → lsq_execute_req (LSQ directly with store data)
  - LDA → fu_operand (Mem FUPool's AddressCalcFU) for eff_addr computation

ADR 0027: Routing B — FUPool handles eff_addr, LSQ independent.
"""

from pymtl3 import CallerIfcCL
from .read_operand_base_cl import ReadOperandBaseCL
from .interfaces.iq_issue_ifc import MemUopType


class ReadOperandMemCL(ReadOperandBaseCL):
    """Memory cluster ReadOperand with STA/STD/LDA routing override."""

    def construct(s, **kwargs):
        super().construct(**kwargs)
        s.lsq_execute_req = CallerIfcCL(Type=object)

    # The base class up_process calls fu_operand for all ops.
    # This override intercepts after base processing and re-routes
    # STD ops from fu_operand to lsq_execute_req.
    # For STA/LDA: passes through to fu_operand (AddressCalcFU).
    # For STD: suppresses fu_operand, calls lsq_execute_req instead.

    def _route_handoff(s, req, wbinfo, operands):
        """Override: route STD to LSQ, STA/LDA to FUPool."""
        if req.uop_type == MemUopType.STD:
            # STD: send to LSQ directly (store data)
            from .interfaces.fu_operand_ifc import FUOperandReq
            s.lsq_execute_req(FUOperandReq(
                valid=True,
                inst=req.inst,
                operands_data=operands,
                op_class=req.inst.op_class if req.inst else "No_OpClass",
                seqnum=req.inst.seqnum if req.inst else 0,
                dest_count=0,
                fu_idx=req.fu_idx,
                squashed=req.squashed,
                inst_list_idx=0,
                wbinfo=wbinfo,
            ))
            return False  # suppress fu_operand
        # STA / LDA / NONE: route to FUPool (AddressCalcFU for STA/LDA)
        return True  # allow base class fu_operand
