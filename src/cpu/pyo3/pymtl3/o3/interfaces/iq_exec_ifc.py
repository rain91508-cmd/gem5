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
class DynInstIQExec:
    """Dynamic instruction fields for IQ → Execute (Section 3.4.9)"""

    iqis_seqnum: int = 0
    iqis_tid: int = 0
    iqis_op_class: int = 0
    iqis_fu_idx: int = 0
    iqis_phys_src_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxSrcRegs
    )
    iqis_phys_dest_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxDestRegs
    )
    iqis_is_mem_ref: bool = False
    iqis_is_load: bool = False
    iqis_is_store: bool = False
    iqis_eff_addr: int = 0
    iqis_pc: int = 0
    iqis_static_opcode: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iqis_seqnum": _u48(self.iqis_seqnum),
            "iqis_tid": self.iqis_tid,
            "iqis_op_class": self.iqis_op_class,
            "iqis_fu_idx": self.iqis_fu_idx,
            "iqis_phys_src_reg": [r.to_dict() for r in self.iqis_phys_src_reg],
            "iqis_phys_dest_reg": [
                r.to_dict() for r in self.iqis_phys_dest_reg
            ],
            "iqis_is_mem_ref": bool(self.iqis_is_mem_ref),
            "iqis_is_load": bool(self.iqis_is_load),
            "iqis_is_store": bool(self.iqis_is_store),
            "iqis_eff_addr": _u64(self.iqis_eff_addr),
            "iqis_pc": _u64(self.iqis_pc),
            "iqis_static_opcode": _u32(self.iqis_static_opcode),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstIQExec":
        return cls(
            iqis_seqnum=d.get("iqis_seqnum", 0),
            iqis_tid=d.get("iqis_tid", 0),
            iqis_op_class=d.get("iqis_op_class", 0),
            iqis_fu_idx=d.get("iqis_fu_idx", 0),
            iqis_phys_src_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "iqis_phys_src_reg", [PhysRegId().to_dict()] * P.MaxSrcRegs
                )
            ],
            iqis_phys_dest_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "iqis_phys_dest_reg",
                    [PhysRegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            iqis_is_mem_ref=d.get("iqis_is_mem_ref", False),
            iqis_is_load=d.get("iqis_is_load", False),
            iqis_is_store=d.get("iqis_is_store", False),
            iqis_eff_addr=d.get("iqis_eff_addr", 0),
            iqis_pc=d.get("iqis_pc", 0),
            iqis_static_opcode=d.get("iqis_static_opcode", 0),
        )


@dataclass
class IQToExecReq:
    """IQ → Execute request (Section 3.1.8)"""

    ie_valid: List[bool] = field(default_factory=lambda: [False] * P.MaxWidth)
    ie_insts: List[DynInstIQExec] = field(default_factory=list)
    ie_size: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ie_valid": [bool(v) for v in self.ie_valid],
            "ie_insts": [inst.to_dict() for inst in self.ie_insts],
            "ie_size": self.ie_size,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IQToExecReq":
        return cls(
            ie_valid=d.get("ie_valid", [False] * P.MaxWidth),
            ie_insts=[
                DynInstIQExec.from_dict(i) for i in d.get("ie_insts", [])
            ],
            ie_size=d.get("ie_size", 0),
        )
