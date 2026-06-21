"""ICache↔Memory interface dataclasses (Spec Section 1.3–1.4)."""

from dataclasses import dataclass
from typing import Any, Dict

from .types import _u16, _u64


@dataclass
class ICacheMemReq:
    """ICache → Memory fetch request (Spec Section 1.3).

    Signals:
      - mem_req_valid: Request valid
      - mem_req_paddr: Physical address (post-ITLB translation)
      - mem_req_size: Transfer size in bytes
      - mem_req_mshr_id: MSHR entry ID for response matching
      - mem_req_tid: Thread ID
    """

    mem_req_valid: bool = False
    mem_req_paddr: int = 0
    mem_req_size: int = 64
    mem_req_mshr_id: int = 0
    mem_req_tid: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mem_req_valid": bool(self.mem_req_valid),
            "mem_req_paddr": _u64(self.mem_req_paddr),
            "mem_req_size": self.mem_req_size,
            "mem_req_mshr_id": self.mem_req_mshr_id,
            "mem_req_tid": self.mem_req_tid,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ICacheMemReq":
        return cls(
            mem_req_valid=d.get("mem_req_valid", False),
            mem_req_paddr=d.get("mem_req_paddr", 0),
            mem_req_size=d.get("mem_req_size", 64),
            mem_req_mshr_id=d.get("mem_req_mshr_id", 0),
            mem_req_tid=d.get("mem_req_tid", 0),
        )


@dataclass
class ICacheMemResp:
    """Memory → ICache fetch response (Spec Section 1.4).

    Signals:
      - mem_resp_valid: Memory response valid
      - mem_resp_data: Cache line data from memory
      - mem_resp_mshr_id: MSHR entry ID
      - mem_resp_error: Memory error (uncorrectable)
    """

    mem_resp_valid: bool = False
    mem_resp_data: int = 0
    mem_resp_mshr_id: int = 0
    mem_resp_error: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mem_resp_valid": bool(self.mem_resp_valid),
            "mem_resp_data": _u64(self.mem_resp_data),
            "mem_resp_mshr_id": self.mem_resp_mshr_id,
            "mem_resp_error": bool(self.mem_resp_error),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ICacheMemResp":
        return cls(
            mem_resp_valid=d.get("mem_resp_valid", False),
            mem_resp_data=d.get("mem_resp_data", 0),
            mem_resp_mshr_id=d.get("mem_resp_mshr_id", 0),
            mem_resp_error=d.get("mem_resp_error", False),
        )
