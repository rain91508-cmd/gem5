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
class DynInstFetchDecode:
    """Dynamic instruction fields for Fetch → Decode (Section 3.4.1)"""

    fd_inst_seqnum: int = 0
    fd_inst_tid: int = 0
    fd_inst_pc: int = 0
    fd_inst_pred_pc: int = 0
    fd_inst_is_macroop: bool = False
    fd_inst_static_opcode: int = 0
    fd_inst_num_srcs: int = 0
    fd_inst_num_dests: int = 0
    fd_inst_flat_dest_reg: List[RegId] = field(
        default_factory=lambda: [RegId()] * P.MaxDestRegs
    )
    fd_inst_is_nop: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fd_inst_seqnum": _u48(self.fd_inst_seqnum),
            "fd_inst_tid": self.fd_inst_tid,
            "fd_inst_pc": _u64(self.fd_inst_pc),
            "fd_inst_pred_pc": _u64(self.fd_inst_pred_pc),
            "fd_inst_is_macroop": bool(self.fd_inst_is_macroop),
            "fd_inst_static_opcode": _u32(self.fd_inst_static_opcode),
            "fd_inst_num_srcs": self.fd_inst_num_srcs,
            "fd_inst_num_dests": self.fd_inst_num_dests,
            "fd_inst_flat_dest_reg": [
                r.to_dict() for r in self.fd_inst_flat_dest_reg
            ],
            "fd_inst_is_nop": bool(self.fd_inst_is_nop),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstFetchDecode":
        return cls(
            fd_inst_seqnum=d.get("fd_inst_seqnum", 0),
            fd_inst_tid=d.get("fd_inst_tid", 0),
            fd_inst_pc=d.get("fd_inst_pc", 0),
            fd_inst_pred_pc=d.get("fd_inst_pred_pc", 0),
            fd_inst_is_macroop=d.get("fd_inst_is_macroop", False),
            fd_inst_static_opcode=d.get("fd_inst_static_opcode", 0),
            fd_inst_num_srcs=d.get("fd_inst_num_srcs", 0),
            fd_inst_num_dests=d.get("fd_inst_num_dests", 0),
            fd_inst_flat_dest_reg=[
                RegId.from_dict(r)
                for r in d.get(
                    "fd_inst_flat_dest_reg",
                    [RegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            fd_inst_is_nop=d.get("fd_inst_is_nop", False),
        )


@dataclass
class FetchToDecodeReq:
    """Fetch → Decode request (Section 3.1.3)"""

    fd_valid: List[bool] = field(default_factory=lambda: [False] * P.MaxWidth)
    fd_insts: List[DynInstFetchDecode] = field(default_factory=list)
    fd_size: int = 0
    fd_fetch_fault: FaultInfo = field(default_factory=FaultInfo)
    fd_fault_seqnum: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fd_valid": [bool(v) for v in self.fd_valid],
            "fd_insts": [inst.to_dict() for inst in self.fd_insts],
            "fd_size": self.fd_size,
            "fd_fetch_fault": self.fd_fetch_fault.to_dict(),
            "fd_fault_seqnum": _u48(self.fd_fault_seqnum),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FetchToDecodeReq":
        return cls(
            fd_valid=d.get("fd_valid", [False] * P.MaxWidth),
            fd_insts=[
                DynInstFetchDecode.from_dict(i) for i in d.get("fd_insts", [])
            ],
            fd_size=d.get("fd_size", 0),
            fd_fetch_fault=FaultInfo.from_dict(
                d.get("fd_fetch_fault", FaultInfo().to_dict())
            ),
            fd_fault_seqnum=d.get("fd_fault_seqnum", 0),
        )
