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
class LSQToDCacheReq:
    """LSQ → D-Cache request (Section 3.3.9)"""

    dcache_req_valid: bool = False
    dcache_req_addr: int = 0
    dcache_req_is_load: bool = False
    dcache_req_data: int = 0
    dcache_req_size: int = 0
    dcache_req_flags: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dcache_req_valid": bool(self.dcache_req_valid),
            "dcache_req_addr": _u64(self.dcache_req_addr),
            "dcache_req_is_load": bool(self.dcache_req_is_load),
            "dcache_req_data": _u64(self.dcache_req_data),
            "dcache_req_size": self.dcache_req_size,
            "dcache_req_flags": self.dcache_req_flags,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "LSQToDCacheReq":
        return cls(
            dcache_req_valid=d.get("dcache_req_valid", False),
            dcache_req_addr=d.get("dcache_req_addr", 0),
            dcache_req_is_load=d.get("dcache_req_is_load", False),
            dcache_req_data=d.get("dcache_req_data", 0),
            dcache_req_size=d.get("dcache_req_size", 0),
            dcache_req_flags=d.get("dcache_req_flags", 0),
        )


@dataclass
class DCacheToLSQResp:
    """D-Cache → LSQ response (Section 3.3.9)"""

    dcache_resp_valid: bool = False
    dcache_resp_data: int = 0
    dcache_resp_fault: FaultInfo = field(default_factory=FaultInfo)
    dcache_resp_retry: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dcache_resp_valid": bool(self.dcache_resp_valid),
            "dcache_resp_data": _u64(self.dcache_resp_data),
            "dcache_resp_fault": self.dcache_resp_fault.to_dict(),
            "dcache_resp_retry": bool(self.dcache_resp_retry),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DCacheToLSQResp":
        return cls(
            dcache_resp_valid=d.get("dcache_resp_valid", False),
            dcache_resp_data=d.get("dcache_resp_data", 0),
            dcache_resp_fault=FaultInfo.from_dict(
                d.get("dcache_resp_fault", FaultInfo().to_dict())
            ),
            dcache_resp_retry=d.get("dcache_resp_retry", False),
        )
