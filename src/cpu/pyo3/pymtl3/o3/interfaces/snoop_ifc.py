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
class SnoopInvReq:
    """D-Cache Snoop → LSQ invalidation request (Section 3.3.19)"""

    snoop_inv_valid: bool = False
    snoop_inv_addr: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "snoop_inv_valid": bool(self.snoop_inv_valid),
            "snoop_inv_addr": _u64(self.snoop_inv_addr),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SnoopInvReq":
        return cls(
            snoop_inv_valid=d.get("snoop_inv_valid", False),
            snoop_inv_addr=d.get("snoop_inv_addr", 0),
        )


@dataclass
class SnoopResp:
    """LSQ → D-Cache Snoop response (Section 3.3.19)"""

    snoop_resp_valid: bool = False
    snoop_violation: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "snoop_resp_valid": bool(self.snoop_resp_valid),
            "snoop_violation": bool(self.snoop_violation),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SnoopResp":
        return cls(
            snoop_resp_valid=d.get("snoop_resp_valid", False),
            snoop_violation=d.get("snoop_violation", False),
        )
