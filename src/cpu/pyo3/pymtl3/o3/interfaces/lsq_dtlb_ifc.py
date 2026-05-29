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
class LSQToDTLBReq:
    """LSQ → DTLB request (Section 3.3.18)"""

    dtlb_req_valid: bool = False
    dtlb_req_vaddr: int = 0
    dtlb_req_tid: int = 0
    dtlb_req_is_load: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dtlb_req_valid": bool(self.dtlb_req_valid),
            "dtlb_req_vaddr": _u64(self.dtlb_req_vaddr),
            "dtlb_req_tid": self.dtlb_req_tid,
            "dtlb_req_is_load": bool(self.dtlb_req_is_load),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "LSQToDTLBReq":
        return cls(
            dtlb_req_valid=d.get("dtlb_req_valid", False),
            dtlb_req_vaddr=d.get("dtlb_req_vaddr", 0),
            dtlb_req_tid=d.get("dtlb_req_tid", 0),
            dtlb_req_is_load=d.get("dtlb_req_is_load", False),
        )


@dataclass
class DTLBToLSQResp:
    """DTLB → LSQ response (Section 3.3.18)"""

    dtlb_resp_valid: bool = False
    dtlb_resp_paddr: int = 0
    dtlb_resp_fault: FaultInfo = field(default_factory=FaultInfo)
    dtlb_resp_miss: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dtlb_resp_valid": bool(self.dtlb_resp_valid),
            "dtlb_resp_paddr": _u64(self.dtlb_resp_paddr),
            "dtlb_resp_fault": self.dtlb_resp_fault.to_dict(),
            "dtlb_resp_miss": bool(self.dtlb_resp_miss),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DTLBToLSQResp":
        return cls(
            dtlb_resp_valid=d.get("dtlb_resp_valid", False),
            dtlb_resp_paddr=d.get("dtlb_resp_paddr", 0),
            dtlb_resp_fault=FaultInfo.from_dict(
                d.get("dtlb_resp_fault", FaultInfo().to_dict())
            ),
            dtlb_resp_miss=d.get("dtlb_resp_miss", False),
        )
