"""IQ → ReadOperand issue request dataclass (IQ grilling 2026-07-09, ADR 0028).

The IQ sends this bundle to ReadOperand when an instruction is selected for issue.
ReadOperand reads source operands from PhysRegFile, builds WBInfo, and routes to
FUPool (non-mem ops) or LSQ (mem ops) per op_class.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Optional


class MemUopType(Enum):
    """Memory micro-op type for STA/STD/LDA decomposition (ADR 0027)."""
    NONE = 0   # Not a mem micro-op
    STA = 1    # Store Address — compute eff_addr via AddressCalcFU
    STD = 2    # Store Data — deliver data to LSQ
    LDA = 3    # Load Address — compute eff_addr via AddressCalcFU
    AMO = 4    # rv64ua: AMO combined uop — fire BOTH load + store addr to LSQ
    SC = 5     # rv64ua: SC persistent uop — store addr + dest result


@dataclass
class IQIssueReq:
    """IQ → ReadOperand issue request (one issued instruction).

    Fields:
        inst:      Instruction object (has all decode/rename metadata per D1).
                   ReadOperand reads inst.phys_src_reg[s] for operand read,
                   inst.phys_dest_reg[d] for WBInfo population.
        fu_idx:    Allocated FU index within the target cluster.
        squashed:  Lazy squash flag (seqnum > squash_boundary[tid] at issue time).
    """
    inst: Any = None
    fu_idx: int = 0
    squashed: bool = False
    uop_type: Optional[MemUopType] = None  # MemIQ STA/STD/LDA (ADR 0027)
    lq_idx: int = -1   # for LDA/STA: write eff_addr to LQ
    sq_idx: int = -1   # for STA/STD: write eff_addr/data to SQ
    # P1 (plan-set 2026-09-05): ROB slot index of the issuing instruction,
    # stored on the IQ entry at install and carried on the issue bundle so
    # downstream completion bundles can key ROB updates on rob_idx.
    rob_idx: int = 0
    # P7: the issuing instruction's alloc position (carried like rob_idx so
    # ReadOperand/FU/WB range checks compare positions, not seqnums).
    alloc_no: int = 0

    def to_dict(self) -> Dict:
        return {
            "inst": None,  # Python object reference, not serializable
            "fu_idx": int(self.fu_idx),
            "squashed": bool(self.squashed),
            "rob_idx": int(self.rob_idx),
            "alloc_no": int(self.alloc_no),
        }

    @classmethod
    def from_dict(cls, d: Dict) -> "IQIssueReq":
        return cls(
            inst=d.get("inst", None),
            fu_idx=d.get("fu_idx", 0),
            squashed=d.get("squashed", False),
            rob_idx=d.get("rob_idx", 0),
            alloc_no=d.get("alloc_no", 0),
        )
