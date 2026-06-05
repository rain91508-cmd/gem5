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
class FetchToITLBReq:
    """Fetch → ITLB request (Section 3.3.16)"""

    itlb_req_valid: bool = False
    itlb_req_vaddr: int = 0
    itlb_req_tid: int = 0
    itlb_req_mode: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "itlb_req_valid": bool(self.itlb_req_valid),
            "itlb_req_vaddr": _u64(self.itlb_req_vaddr),
            "itlb_req_tid": self.itlb_req_tid,
            "itlb_req_mode": self.itlb_req_mode,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FetchToITLBReq":
        return cls(
            itlb_req_valid=d.get("itlb_req_valid", False),
            itlb_req_vaddr=d.get("itlb_req_vaddr", 0),
            itlb_req_tid=d.get("itlb_req_tid", 0),
            itlb_req_mode=d.get("itlb_req_mode", 0),
        )


@dataclass
class ITLBToFetchResp:
    """ITLB → Fetch response (Section 3.3.16)"""

    itlb_resp_valid: bool = False
    itlb_resp_paddr: int = 0
    itlb_resp_fault: FaultInfo = field(default_factory=FaultInfo)
    itlb_resp_ready: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "itlb_resp_valid": bool(self.itlb_resp_valid),
            "itlb_resp_paddr": _u64(self.itlb_resp_paddr),
            "itlb_resp_fault": self.itlb_resp_fault.to_dict(),
            "itlb_resp_ready": bool(self.itlb_resp_ready),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ITLBToFetchResp":
        return cls(
            itlb_resp_valid=d.get("itlb_resp_valid", False),
            itlb_resp_paddr=d.get("itlb_resp_paddr", 0),
            itlb_resp_fault=FaultInfo.from_dict(
                d.get("itlb_resp_fault", FaultInfo().to_dict())
            ),
            itlb_resp_ready=d.get("itlb_resp_ready", True),
        )
