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

    cmt_fl_free_req_valid: List[bool] = field(
        default_factory=lambda: [False] * (P.MaxWidth * P.MaxDestRegs)
    )
    cmt_fl_free_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [
            PhysRegId() for _ in range(P.MaxWidth * P.MaxDestRegs)
        ]
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cmt_fl_free_req_valid": [
                bool(v) for v in self.cmt_fl_free_req_valid
            ],
            "cmt_fl_free_phys_reg": [
                r.to_dict() for r in self.cmt_fl_free_phys_reg
            ],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CommitFreeListReq":
        return cls(
            cmt_fl_free_req_valid=d.get(
                "cmt_fl_free_req_valid", [False] * (P.MaxWidth * P.MaxDestRegs)
            ),
            cmt_fl_free_phys_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "cmt_fl_free_phys_reg",
                    [PhysRegId().to_dict()] * (P.MaxWidth * P.MaxDestRegs),
                )
            ],
        )
