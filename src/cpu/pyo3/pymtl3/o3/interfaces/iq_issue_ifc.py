"""IQ → ReadOperand issue request dataclass (IQ grilling 2026-07-09, ADR 0028).

The IQ sends this bundle to ReadOperand when an instruction is selected for issue.
ReadOperand reads source operands from PhysRegFile, builds WBInfo, and routes to
FUPool (non-mem ops) or LSQ (mem ops) per op_class.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Dict, Optional

from .inst_snapshot_ifc import InstSnapshot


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
        inst:      InstSnapshot (has all decode/rename metadata per D1).
                   ReadOperand reads inst.phys_src_reg[s] for operand read,
                   inst.phys_dest_reg[d] for WBInfo population.
        fu_idx:    Allocated FU index within the target cluster.
        squashed:  Lazy squash flag — set at issue time when the entry's
                   allocation position is inside the squashing SRE's range
                   (ADR 0010 `alloc_no > sre.boundary_pos`; the pre-P7
                   spelling was `seqnum > squash_boundary[tid]`).
    """
    inst: Optional[InstSnapshot] = None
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
    # SRE-cancel: the instruction's dispatch-assigned SRE id, carried so the
    # commit-side cancel test indexes its own SRE directly (no CAM scan).
    sre_id: int = -1

    def to_dict(self) -> Dict:
        return {
            "inst": None,  # Python object reference, not serializable
            "fu_idx": int(self.fu_idx),
            "squashed": bool(self.squashed),
            # D1 audit: uop_type/lq_idx/sq_idx were absent from BOTH to_dict
            # and from_dict, so a serialize round-trip silently dropped the
            # memory-uop routing (ADR 0030) and could misroute a re-issued
            # LDA/STA/STD.  Serialized as the enum NAME for a faithful
            # round-trip (str(enum) is not invertible across Python versions).
            "uop_type": (
                self.uop_type.name if self.uop_type is not None else None
            ),
            "lq_idx": int(self.lq_idx),
            "sq_idx": int(self.sq_idx),
            "rob_idx": int(self.rob_idx),
            "alloc_no": int(self.alloc_no),
            "sre_id": int(self.sre_id),
        }

    @classmethod
    def from_dict(cls, d: Dict) -> "IQIssueReq":
        _uop = d.get("uop_type", None)
        if isinstance(_uop, str):
            try:
                _uop = MemUopType[_uop]
            except KeyError:
                _uop = None
        return cls(
            inst=d.get("inst", None),
            fu_idx=d.get("fu_idx", 0),
            squashed=d.get("squashed", False),
            uop_type=_uop,
            lq_idx=d.get("lq_idx", -1),
            sq_idx=d.get("sq_idx", -1),
            rob_idx=d.get("rob_idx", 0),
            alloc_no=d.get("alloc_no", 0),
            sre_id=d.get("sre_id", -1),
        )
