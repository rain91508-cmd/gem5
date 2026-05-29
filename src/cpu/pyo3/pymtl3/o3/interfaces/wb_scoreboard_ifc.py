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
class WBToScoreboardReq:
    """WB → Scoreboard set request (Section 3.3.10)"""

    wb_sb_set_req_valid: bool = False
    wb_sb_set_phys_reg: PhysRegId = field(default_factory=PhysRegId)
    wb_sb_set_pinned_writes_remaining: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "wb_sb_set_req_valid": bool(self.wb_sb_set_req_valid),
            "wb_sb_set_phys_reg": self.wb_sb_set_phys_reg.to_dict(),
            "wb_sb_set_pinned_writes_remaining": self.wb_sb_set_pinned_writes_remaining,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "WBToScoreboardReq":
        return cls(
            wb_sb_set_req_valid=d.get("wb_sb_set_req_valid", False),
            wb_sb_set_phys_reg=PhysRegId.from_dict(
                d.get("wb_sb_set_phys_reg", {})
            ),
            wb_sb_set_pinned_writes_remaining=d.get(
                "wb_sb_set_pinned_writes_remaining", 0
            ),
        )
