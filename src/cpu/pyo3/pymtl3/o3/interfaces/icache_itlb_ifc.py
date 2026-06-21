"""ICache↔ITLB interface dataclasses (Spec Section 1.5–1.6).

The spec originally treated the ITLB as internal to the I-cache block.  The
implementation interfaces with an external ITLB.  Because ITLB lookup is
performed only on a cache miss, the request/response pair is identified by the
MSHR ID rather than by the fetch transaction ID or virtual address.
"""

from dataclasses import dataclass
from typing import Any, Dict

from .types import _u16, _u64


ITLB_ACCESS_EXECUTE = 0


@dataclass
class ICacheITLBReq:
    """ICache → ITLB translation request (Spec Section 1.5).

    Signals:
      - itlb_req_valid: Translation request valid
      - itlb_req_mshr_id: MSHR entry ID for response matching
      - itlb_req_vaddr: Virtual address to translate
      - itlb_req_tid: Thread ID (selects ASID)
      - itlb_req_type: Access type: Execute (0)
    """

    itlb_req_valid: bool = False
    itlb_req_mshr_id: int = 0
    itlb_req_vaddr: int = 0
    itlb_req_tid: int = 0
    itlb_req_type: int = ITLB_ACCESS_EXECUTE

    def to_dict(self) -> Dict[str, Any]:
        return {
            "itlb_req_valid": bool(self.itlb_req_valid),
            "itlb_req_mshr_id": self.itlb_req_mshr_id,
            "itlb_req_vaddr": _u64(self.itlb_req_vaddr),
            "itlb_req_tid": self.itlb_req_tid,
            "itlb_req_type": self.itlb_req_type,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ICacheITLBReq":
        return cls(
            itlb_req_valid=d.get("itlb_req_valid", False),
            itlb_req_mshr_id=d.get("itlb_req_mshr_id", 0),
            itlb_req_vaddr=d.get("itlb_req_vaddr", 0),
            itlb_req_tid=d.get("itlb_req_tid", 0),
            itlb_req_type=d.get("itlb_req_type", ITLB_ACCESS_EXECUTE),
        )


@dataclass
class ICacheITLBResp:
    """ITLB → ICache translation response (Spec Section 1.6).

    Signals:
      - itlb_resp_valid: Translation complete
      - itlb_resp_mshr_id: MSHR entry ID (matches request)
      - itlb_resp_paddr: Translated physical address
      - itlb_resp_fault: Translation fault (0 = no fault)
      - itlb_resp_perm: Page permissions (R/W/X bits)
    """

    itlb_resp_valid: bool = False
    itlb_resp_mshr_id: int = 0
    itlb_resp_paddr: int = 0
    itlb_resp_fault: int = 0
    itlb_resp_perm: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "itlb_resp_valid": bool(self.itlb_resp_valid),
            "itlb_resp_mshr_id": self.itlb_resp_mshr_id,
            "itlb_resp_paddr": _u64(self.itlb_resp_paddr),
            "itlb_resp_fault": _u16(self.itlb_resp_fault),
            "itlb_resp_perm": self.itlb_resp_perm,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ICacheITLBResp":
        return cls(
            itlb_resp_valid=d.get("itlb_resp_valid", False),
            itlb_resp_mshr_id=d.get("itlb_resp_mshr_id", 0),
            itlb_resp_paddr=d.get("itlb_resp_paddr", 0),
            itlb_resp_fault=d.get("itlb_resp_fault", 0),
            itlb_resp_perm=d.get("itlb_resp_perm", 0),
        )
