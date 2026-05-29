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
class DynInstRenameIEW:
    """Dynamic instruction fields for Rename → IEW (Section 3.4.3)"""

    ri_inst_seqnum: int = 0
    ri_inst_tid: int = 0
    ri_inst_pc: int = 0
    ri_inst_pred_pc: int = 0
    ri_inst_is_macroop: bool = False
    ri_inst_static_opcode: int = 0
    ri_inst_num_srcs: int = 0
    ri_inst_num_dests: int = 0
    ri_inst_flat_dest_reg: List[RegId] = field(
        default_factory=lambda: [RegId()] * P.MaxDestRegs
    )
    ri_inst_phys_dest_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxDestRegs
    )
    ri_inst_prev_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxDestRegs
    )
    ri_inst_phys_src_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxSrcRegs
    )
    ri_inst_src_ready: List[bool] = field(
        default_factory=lambda: [False] * P.MaxSrcRegs
    )
    ri_inst_is_nop: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ri_inst_seqnum": _u48(self.ri_inst_seqnum),
            "ri_inst_tid": self.ri_inst_tid,
            "ri_inst_pc": _u64(self.ri_inst_pc),
            "ri_inst_pred_pc": _u64(self.ri_inst_pred_pc),
            "ri_inst_is_macroop": bool(self.ri_inst_is_macroop),
            "ri_inst_static_opcode": _u32(self.ri_inst_static_opcode),
            "ri_inst_num_srcs": self.ri_inst_num_srcs,
            "ri_inst_num_dests": self.ri_inst_num_dests,
            "ri_inst_flat_dest_reg": [
                r.to_dict() for r in self.ri_inst_flat_dest_reg
            ],
            "ri_inst_phys_dest_reg": [
                r.to_dict() for r in self.ri_inst_phys_dest_reg
            ],
            "ri_inst_prev_phys_reg": [
                r.to_dict() for r in self.ri_inst_prev_phys_reg
            ],
            "ri_inst_phys_src_reg": [
                r.to_dict() for r in self.ri_inst_phys_src_reg
            ],
            "ri_inst_src_ready": [bool(v) for v in self.ri_inst_src_ready],
            "ri_inst_is_nop": bool(self.ri_inst_is_nop),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstRenameIEW":
        return cls(
            ri_inst_seqnum=d.get("ri_inst_seqnum", 0),
            ri_inst_tid=d.get("ri_inst_tid", 0),
            ri_inst_pc=d.get("ri_inst_pc", 0),
            ri_inst_pred_pc=d.get("ri_inst_pred_pc", 0),
            ri_inst_is_macroop=d.get("ri_inst_is_macroop", False),
            ri_inst_static_opcode=d.get("ri_inst_static_opcode", 0),
            ri_inst_num_srcs=d.get("ri_inst_num_srcs", 0),
            ri_inst_num_dests=d.get("ri_inst_num_dests", 0),
            ri_inst_flat_dest_reg=[
                RegId.from_dict(r)
                for r in d.get(
                    "ri_inst_flat_dest_reg",
                    [RegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            ri_inst_phys_dest_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "ri_inst_phys_dest_reg",
                    [PhysRegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            ri_inst_prev_phys_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "ri_inst_prev_phys_reg",
                    [PhysRegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            ri_inst_phys_src_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "ri_inst_phys_src_reg",
                    [PhysRegId().to_dict()] * P.MaxSrcRegs,
                )
            ],
            ri_inst_src_ready=d.get(
                "ri_inst_src_ready", [False] * P.MaxSrcRegs
            ),
            ri_inst_is_nop=d.get("ri_inst_is_nop", False),
        )


@dataclass
class RenameToIEWReq:
    """Rename → IEW request (Section 3.1.5)"""

    ri_valid: List[bool] = field(default_factory=lambda: [False] * P.MaxWidth)
    ri_insts: List[DynInstRenameIEW] = field(default_factory=list)
    ri_size: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ri_valid": [bool(v) for v in self.ri_valid],
            "ri_insts": [inst.to_dict() for inst in self.ri_insts],
            "ri_size": self.ri_size,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameToIEWReq":
        return cls(
            ri_valid=d.get("ri_valid", [False] * P.MaxWidth),
            ri_insts=[
                DynInstRenameIEW.from_dict(i) for i in d.get("ri_insts", [])
            ],
            ri_size=d.get("ri_size", 0),
        )
