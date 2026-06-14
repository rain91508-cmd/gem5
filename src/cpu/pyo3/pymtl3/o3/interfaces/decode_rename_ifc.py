from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Any,
    Dict,
    List,
)

from ..params import O3Params as P
from .types import (
    FaultInfo,
    PhysRegId,
    RegId,
    _u32,
    _u48,
    _u64,
)


@dataclass
class DynInstDecodeRename:
    """Dynamic instruction fields for Decode → Rename (Section 3.4.2)"""

    dr_inst_seqnum: int = 0
    dr_inst_tid: int = 0
    dr_inst_pc: int = 0
    dr_inst_pred_pc: int = 0
    dr_inst_is_macroop: bool = False
    dr_inst_static_opcode: int = 0
    dr_inst_op_class: int = 0
    dr_inst_num_srcs: int = 0
    dr_inst_num_dests: int = 0
    dr_inst_flat_dest_reg: List[RegId] = field(
        default_factory=lambda: [RegId()] * P.MaxDestRegs
    )
    dr_inst_is_nop: bool = False
    dr_inst_can_issue: bool = False
    dr_inst_pred_taken: bool = False
    dr_inst_is_branch: bool = False
    dr_inst_is_call: bool = False
    dr_inst_is_return: bool = False
    dr_inst_is_uncond: bool = False
    dr_inst_branch_type: int = 0
    dr_inst_fault: int = 0
    dr_inst_fetch_tick: int = 0
    dr_inst_size: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dr_inst_seqnum": _u48(self.dr_inst_seqnum),
            "dr_inst_tid": self.dr_inst_tid,
            "dr_inst_pc": _u64(self.dr_inst_pc),
            "dr_inst_pred_pc": _u64(self.dr_inst_pred_pc),
            "dr_inst_is_macroop": bool(self.dr_inst_is_macroop),
            "dr_inst_static_opcode": _u32(self.dr_inst_static_opcode),
            "dr_inst_op_class": self.dr_inst_op_class & 0xF,
            "dr_inst_num_srcs": self.dr_inst_num_srcs,
            "dr_inst_num_dests": self.dr_inst_num_dests,
            "dr_inst_flat_dest_reg": [
                r.to_dict() for r in self.dr_inst_flat_dest_reg
            ],
            "dr_inst_is_nop": bool(self.dr_inst_is_nop),
            "dr_inst_can_issue": bool(self.dr_inst_can_issue),
            "dr_inst_pred_taken": bool(self.dr_inst_pred_taken),
            "dr_inst_is_branch": bool(self.dr_inst_is_branch),
            "dr_inst_is_call": bool(self.dr_inst_is_call),
            "dr_inst_is_return": bool(self.dr_inst_is_return),
            "dr_inst_is_uncond": bool(self.dr_inst_is_uncond),
            "dr_inst_branch_type": self.dr_inst_branch_type & 0x7,
            "dr_inst_fault": self.dr_inst_fault,
            "dr_inst_fetch_tick": _u48(self.dr_inst_fetch_tick),
            "dr_inst_size": self.dr_inst_size & 0xFF,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstDecodeRename":
        return cls(
            dr_inst_seqnum=d.get("dr_inst_seqnum", 0),
            dr_inst_tid=d.get("dr_inst_tid", 0),
            dr_inst_pc=d.get("dr_inst_pc", 0),
            dr_inst_pred_pc=d.get("dr_inst_pred_pc", 0),
            dr_inst_is_macroop=d.get("dr_inst_is_macroop", False),
            dr_inst_static_opcode=d.get("dr_inst_static_opcode", 0),
            dr_inst_op_class=d.get("dr_inst_op_class", 0),
            dr_inst_num_srcs=d.get("dr_inst_num_srcs", 0),
            dr_inst_num_dests=d.get("dr_inst_num_dests", 0),
            dr_inst_flat_dest_reg=[
                RegId.from_dict(r)
                for r in d.get(
                    "dr_inst_flat_dest_reg",
                    [RegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            dr_inst_is_nop=d.get("dr_inst_is_nop", False),
            dr_inst_can_issue=d.get("dr_inst_can_issue", False),
            dr_inst_pred_taken=d.get("dr_inst_pred_taken", False),
            dr_inst_is_branch=d.get("dr_inst_is_branch", False),
            dr_inst_is_call=d.get("dr_inst_is_call", False),
            dr_inst_is_return=d.get("dr_inst_is_return", False),
            dr_inst_is_uncond=d.get("dr_inst_is_uncond", False),
            dr_inst_branch_type=d.get("dr_inst_branch_type", 0),
            dr_inst_fault=d.get("dr_inst_fault", 0),
            dr_inst_fetch_tick=d.get("dr_inst_fetch_tick", 0),
            dr_inst_size=d.get("dr_inst_size", 0),
        )


@dataclass
class DecodeToRenameReq:
    """Decode → Rename request (Section 3.1.4)"""

    dr_valid: List[bool] = field(default_factory=lambda: [False] * P.MaxWidth)
    dr_insts: List[DynInstDecodeRename] = field(default_factory=list)
    dr_size: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dr_valid": [bool(v) for v in self.dr_valid],
            "dr_insts": [inst.to_dict() for inst in self.dr_insts],
            "dr_size": self.dr_size,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DecodeToRenameReq":
        return cls(
            dr_valid=d.get("dr_valid", [False] * P.MaxWidth),
            dr_insts=[
                DynInstDecodeRename.from_dict(i) for i in d.get("dr_insts", [])
            ],
            dr_size=d.get("dr_size", 0),
        )
