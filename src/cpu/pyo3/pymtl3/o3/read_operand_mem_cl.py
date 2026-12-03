"""ReadOperandMemCL — Memory cluster operand read (2026-07-09, Round 8b).

Overrides base class handoff for STA/STD/LDA routing:
  - STA → fu_operand (Mem FUPool's AddressCalcFU) for eff_addr computation
  - STD → LSQ execute_store_data (caller port) with store data
  - LDA → fu_operand (Mem FUPool's AddressCalcFU) for eff_addr computation

ADR 0027: Routing B — FUPool handles eff_addr, LSQ independent.
IEW-1 fix: the STD path is a CallerIfcCL port, wired by IEWCL to
its own lsq_execute_store_data port (pass-through to the LSQ).
"""

from pymtl3 import CallerIfcCL

from .read_operand_base_cl import ReadOperandBaseCL
from .interfaces.iq_issue_ifc import MemUopType


class ReadOperandMemCL(ReadOperandBaseCL):
    """Memory cluster ReadOperand with STA/STD/LDA routing override."""

    def construct(s, **kwargs):
        super().construct(**kwargs)
        # LSQ execute_store_data, as a caller port: IEWCL wires it to
        # its own lsq_execute_store_data port (the pass-through to the
        # LSQ).  Unwired (standalone tests) the STD handoff is skipped.
        s.execute_store_data = CallerIfcCL()

        def _route_handoff(req, wbinfo, operands, num_src):
            """Override: route STD to LSQ, STA/LDA/NONE to FUPool."""
            if req.uop_type == MemUopType.STD:
                # STD: send store data to LSQ directly via the port.
                # execute_store_data signature: (sq_idx, data, tid, squashed=False)
                # Store data is rs2 (last source register for stores).
                # Both int stores (SW: [rs1=base, rs2=data]) and float
                # stores (FSW: [rs1=base, rs2=float_data]) have rs2 as
                # the last operand. Use operands[num_src - 1] for
                # correctness (operands is pre-allocated to MaxSrcRegs
                # with None padding beyond num_src).
                if s.execute_store_data.rdy.method is not None:
                    tid = req.inst.tid if req.inst else 0
                    data = operands[num_src - 1] if num_src > 0 else 0
                    s.execute_store_data(
                        req.sq_idx, data, tid,
                    )
                return False  # suppress fu_operand
            # STA / LDA / NONE: route to FUPool (AddressCalcFU for STA/LDA)
            return True  # allow base class fu_operand

        s._route_handoff = _route_handoff
