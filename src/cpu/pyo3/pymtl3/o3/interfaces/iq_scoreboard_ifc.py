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
class IQScoreboardQueryReq:
    """IQ → Scoreboard query request (Section 3.3.6)"""

    sb_query_valid: bool = False
    sb_query_phys_reg: PhysRegId = field(default_factory=PhysRegId)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sb_query_valid": bool(self.sb_query_valid),
            "sb_query_phys_reg": self.sb_query_phys_reg.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IQScoreboardQueryReq":
        return cls(
            sb_query_valid=d.get("sb_query_valid", False),
            sb_query_phys_reg=PhysRegId.from_dict(
                d.get("sb_query_phys_reg", {})
            ),
        )


@dataclass
class IQScoreboardQueryResp:
    """Scoreboard → IQ query response (Section 3.3.6)"""

    sb_query_ready: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sb_query_ready": bool(self.sb_query_ready),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IQScoreboardQueryResp":
        return cls(
            sb_query_ready=d.get("sb_query_ready", False),
        )
