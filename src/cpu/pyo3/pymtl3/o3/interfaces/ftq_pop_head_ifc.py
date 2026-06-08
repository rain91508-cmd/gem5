"""FTQ pop_head interface (Spec Section 3.4).

Fetch requests to pop the head entry after consuming it.
Includes failure semantics with fail_reason encoding.

Spec reference: Section 3.4 pop_head Interface.
"""

from dataclasses import dataclass
from typing import (
    Any,
    Dict,
)


@dataclass
class PopHeadReq:
    """Pop head request from Fetch.

    Spec reference: Section 3.4 pop_head_req signals.
    """

    tid: int = 0  # Thread ID, MaxThreadBits (4 bits max)

    def to_dict(self) -> Dict[str, Any]:
        return {"tid": self.tid}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PopHeadReq":
        return cls(tid=d.get("tid", 0))


@dataclass
class PopHeadResp:
    """Pop head response from FTQ.

    Spec reference: Section 3.4 pop_head_resp signals.
    """

    valid: bool = False  # Pop operation completed this cycle
    success: bool = False  # Pop succeeded (true) or failed (false)
    fail_reason: int = (
        0  # 0=bpu_history_valid(Case1), 1=LOCKED(Case2), 2-3=reserved (2 bits)
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "success": bool(self.success),
            "fail_reason": self.fail_reason & 0x3,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PopHeadResp":
        return cls(
            valid=d.get("valid", False),
            success=d.get("success", False),
            fail_reason=d.get("fail_reason", 0),
        )
