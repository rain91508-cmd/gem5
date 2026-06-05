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
    _u48,
    _u64,
)


@dataclass
class IQFUPoolReq:
    """IQ → FUPool request (Section 3.3.7)"""

    fu_alloc_req_valid: bool = False
    fu_alloc_op_class: int = 0
    fu_alloc_inst_seqnum: int = 0
    fu_free_req_valid: bool = False
    fu_free_fu_idx: int = 0
    fu_squash_valid: bool = False
    fu_squash_seqnum: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fu_alloc_req_valid": bool(self.fu_alloc_req_valid),
            "fu_alloc_op_class": self.fu_alloc_op_class,
            "fu_alloc_inst_seqnum": _u48(self.fu_alloc_inst_seqnum),
            "fu_free_req_valid": bool(self.fu_free_req_valid),
            "fu_free_fu_idx": self.fu_free_fu_idx,
            "fu_squash_valid": bool(self.fu_squash_valid),
            "fu_squash_seqnum": _u48(self.fu_squash_seqnum),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IQFUPoolReq":
        return cls(
            fu_alloc_req_valid=d.get("fu_alloc_req_valid", False),
            fu_alloc_op_class=d.get("fu_alloc_op_class", 0),
            fu_alloc_inst_seqnum=d.get("fu_alloc_inst_seqnum", 0),
            fu_free_req_valid=d.get("fu_free_req_valid", False),
            fu_free_fu_idx=d.get("fu_free_fu_idx", 0),
            fu_squash_valid=d.get("fu_squash_valid", False),
            fu_squash_seqnum=d.get("fu_squash_seqnum", 0),
        )


@dataclass
class FUPoolToIQResp:
    """FUPool → IQ response (Section 3.3.7)"""

    fu_alloc_resp_valid: bool = False
    fu_alloc_fu_idx: int = 0
    fu_alloc_no_capable: bool = False
    fu_alloc_busy: bool = False
    fu_op_latency: int = 1
    fu_alloc_fu_pipelined: bool = False
    fu_complete_valid: bool = False
    fu_complete_fu_idx: int = 0
    fu_complete_inst_seqnum: int = 0
    fu_complete_free_fu: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fu_alloc_resp_valid": bool(self.fu_alloc_resp_valid),
            "fu_alloc_fu_idx": self.fu_alloc_fu_idx,
            "fu_alloc_no_capable": bool(self.fu_alloc_no_capable),
            "fu_alloc_busy": bool(self.fu_alloc_busy),
            "fu_op_latency": self.fu_op_latency,
            "fu_alloc_fu_pipelined": bool(self.fu_alloc_fu_pipelined),
            "fu_complete_valid": bool(self.fu_complete_valid),
            "fu_complete_fu_idx": self.fu_complete_fu_idx,
            "fu_complete_inst_seqnum": _u48(self.fu_complete_inst_seqnum),
            "fu_complete_free_fu": bool(self.fu_complete_free_fu),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FUPoolToIQResp":
        return cls(
            fu_alloc_resp_valid=d.get("fu_alloc_resp_valid", False),
            fu_alloc_fu_idx=d.get("fu_alloc_fu_idx", 0),
            fu_alloc_no_capable=d.get("fu_alloc_no_capable", False),
            fu_alloc_busy=d.get("fu_alloc_busy", False),
            fu_op_latency=d.get("fu_op_latency", 1),
            fu_alloc_fu_pipelined=d.get("fu_alloc_fu_pipelined", False),
            fu_complete_valid=d.get("fu_complete_valid", False),
            fu_complete_fu_idx=d.get("fu_complete_fu_idx", 0),
            fu_complete_inst_seqnum=d.get("fu_complete_inst_seqnum", 0),
            fu_complete_free_fu=d.get("fu_complete_free_fu", False),
        )
