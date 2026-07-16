"""ReadOperandMemCL — Memory cluster operand read (2026-07-09, Round 8b).

Overrides base class handoff for STA/STD/LDA routing:
  - STA → fu_operand (Mem FUPool's AddressCalcFU) for eff_addr computation
  - STD → LSQ execute_store_data (G5 plain callable) with store data
  - LDA → fu_operand (Mem FUPool's AddressCalcFU) for eff_addr computation

ADR 0027: Routing B — FUPool handles eff_addr, LSQ independent.
IEW-1 fix: uses G5 pattern (cfg_lsq_execute_store_data plain callable)
instead of an unwired CallerIfcCL port.
"""

from .read_operand_base_cl import ReadOperandBaseCL
from .interfaces.iq_issue_ifc import MemUopType


class ReadOperandMemCL(ReadOperandBaseCL):
    """Memory cluster ReadOperand with STA/STD/LDA routing override."""

    def construct(s, cfg_lsq_execute_store_data=None, **kwargs):
        super().construct(**kwargs)
        # G5 pattern: LSQ execute_store_data passed as plain callable.
        # IEWCL wires s.lsq.execute_store_data.method here.
        s._cfg_lsq_execute_store_data = cfg_lsq_execute_store_data

        def _route_handoff(req, wbinfo, operands, num_src):
            """Override: route STD to LSQ, STA/LDA/NONE to FUPool."""
            if req.uop_type == MemUopType.STD:
                # STD: send store data to LSQ directly via G5 callable.
                # execute_store_data signature: (sq_idx, data, tid, inst_list_idx=0)
                # Store data is rs2 (last source register for stores).
                # Both int stores (SW: [rs1=base, rs2=data]) and float
                # stores (FSW: [rs1=base, rs2=float_data]) have rs2 as
                # the last operand. Use operands[num_src - 1] for
                # correctness (operands is pre-allocated to MaxSrcRegs
                # with None padding beyond num_src).
                if s._cfg_lsq_execute_store_data is not None:
                    tid = req.inst.tid if req.inst else 0
                    data = operands[num_src - 1] if num_src > 0 else 0
                    s._cfg_lsq_execute_store_data(
                        req.sq_idx, data, tid, 0,
                    )
                return False  # suppress fu_operand
            # STA / LDA / NONE: route to FUPool (AddressCalcFU for STA/LDA)
            return True  # allow base class fu_operand

        s._route_handoff = _route_handoff
