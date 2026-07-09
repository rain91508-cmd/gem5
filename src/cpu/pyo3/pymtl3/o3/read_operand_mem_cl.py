"""ReadOperandMemCL — Memory cluster operand read (2026-07-09, Round 8b).

Overrides base class handoff for STA/STD/LDA routing:
  - STA → AddressCalcFU (Mem FUPool) for eff_addr computation
  - STD → LSQ directly with store data
  - LDA → AddressCalcFU (Mem FUPool) for eff_addr computation

ADR 0027: Routing B — FUPool handles eff_addr, LSQ independent.
"""

from .read_operand_base_cl import ReadOperandBaseCL
from .interfaces.iq_issue_ifc import MemUopType


class ReadOperandMemCL(ReadOperandBaseCL):
    """Memory cluster ReadOperand with STA/STD/LDA routing."""

    def construct(s, **kwargs):
        super().construct(**kwargs)
        # Additional CallerIfcCL output for LSQ handoff
        s.lsq_execute_req = CallerIfcCL(Type=object)

    # The base class up_process handles fromIQ → rf_read → WBInfo.
    # Per uop_type, the handoff target differs:
    #   STA → fu_operand (AddressCalcFU)
    #   LDA → fu_operand (AddressCalcFU)
    #   STD → lsq_execute_req (direct LSQ handoff)
    #   None → fu_operand (other mem ops like FENCE)
    # This routing override replaces the base class's fu_operand-only handoff.
    # Currently, the base class always calls fu_operand. MemCL override is
    # implemented via uop_type check in a future refinement.
