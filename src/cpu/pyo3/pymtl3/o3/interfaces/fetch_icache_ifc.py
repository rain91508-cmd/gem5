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
    _u16,
    _u64,
)


@dataclass
class FetchToICacheReq:
    """Fetch → I-Cache request (Section 3.3.17)"""

    icache_req_valid: bool = False
    icache_req_vaddr: int = 0
    icache_req_tid: int = 0
    icache_req_txn_id: int = 0
    icache_req_ready: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "icache_req_valid": bool(self.icache_req_valid),
            "icache_req_vaddr": _u64(self.icache_req_vaddr),
            "icache_req_tid": self.icache_req_tid,
            "icache_req_txn_id": _u16(self.icache_req_txn_id),
            "icache_req_ready": bool(self.icache_req_ready),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FetchToICacheReq":
        return cls(
            icache_req_valid=d.get("icache_req_valid", False),
            icache_req_vaddr=d.get("icache_req_vaddr", 0),
            icache_req_tid=d.get("icache_req_tid", 0),
            icache_req_txn_id=d.get("icache_req_txn_id", 0),
            icache_req_ready=d.get("icache_req_ready", True),
        )


@dataclass
class ICacheToFetchResp:
    """I-Cache → Fetch response (Section 3.3.17)"""

    icache_resp_valid: bool = False
    icache_resp_data: int = 0
    icache_resp_txn_id: int = 0
    icache_resp_fault: int = 0
    icache_resp_ready: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "icache_resp_valid": bool(self.icache_resp_valid),
            "icache_resp_data": _u64(self.icache_resp_data),
            "icache_resp_txn_id": _u16(self.icache_resp_txn_id),
            "icache_resp_fault": _u16(self.icache_resp_fault),
            "icache_resp_ready": bool(self.icache_resp_ready),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ICacheToFetchResp":
        return cls(
            icache_resp_valid=d.get("icache_resp_valid", False),
            icache_resp_data=d.get("icache_resp_data", 0),
            icache_resp_txn_id=d.get("icache_resp_txn_id", 0),
            icache_resp_fault=d.get("icache_resp_fault", 0),
            icache_resp_ready=d.get("icache_resp_ready", True),
        )
