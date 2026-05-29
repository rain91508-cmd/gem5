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
class CommitFreeListReq:
    """Commit <-> FreeList request (Section 3.3.14)"""

    cmt_fl_free_req_valid: bool = False
    cmt_fl_free_phys_reg: PhysRegId = field(default_factory=PhysRegId)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cmt_fl_free_req_valid": bool(self.cmt_fl_free_req_valid),
            "cmt_fl_free_phys_reg": self.cmt_fl_free_phys_reg.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CommitFreeListReq":
        return cls(
            cmt_fl_free_req_valid=d.get("cmt_fl_free_req_valid", False),
            cmt_fl_free_phys_reg=PhysRegId.from_dict(
                d.get("cmt_fl_free_phys_reg", PhysRegId().to_dict())
            ),
        )
