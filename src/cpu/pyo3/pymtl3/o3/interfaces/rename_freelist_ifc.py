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
class RenameFreeListReq:
    """Rename <-> FreeList request (Section 3.3.2)"""

    fl_alloc_req_valid: List[bool] = field(
        default_factory=lambda: [False] * (P.MaxWidth * P.MaxDestRegs)
    )
    fl_alloc_req_reg_class: List[int] = field(
        default_factory=lambda: [0] * (P.MaxWidth * P.MaxDestRegs)
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fl_alloc_req_valid": [bool(v) for v in self.fl_alloc_req_valid],
            "fl_alloc_req_reg_class": list(self.fl_alloc_req_reg_class),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameFreeListReq":
        return cls(
            fl_alloc_req_valid=d.get(
                "fl_alloc_req_valid", [False] * (P.MaxWidth * P.MaxDestRegs)
            ),
            fl_alloc_req_reg_class=d.get(
                "fl_alloc_req_reg_class", [0] * (P.MaxWidth * P.MaxDestRegs)
            ),
        )


@dataclass
class RenameFreeListResp:
    """Rename <-> FreeList response (Section 3.3.2)"""

    fl_alloc_resp_valid: List[bool] = field(
        default_factory=lambda: [False] * (P.MaxWidth * P.MaxDestRegs)
    )
    fl_alloc_resp_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [
            PhysRegId() for _ in range(P.MaxWidth * P.MaxDestRegs)
        ]
    )
    fl_alloc_empty: List[bool] = field(
        default_factory=lambda: [False] * P.NumRegClasses
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fl_alloc_resp_valid": [bool(v) for v in self.fl_alloc_resp_valid],
            "fl_alloc_resp_phys_reg": [
                r.to_dict() for r in self.fl_alloc_resp_phys_reg
            ],
            "fl_alloc_empty": [bool(v) for v in self.fl_alloc_empty],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameFreeListResp":
        return cls(
            fl_alloc_resp_valid=d.get(
                "fl_alloc_resp_valid", [False] * (P.MaxWidth * P.MaxDestRegs)
            ),
            fl_alloc_resp_phys_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "fl_alloc_resp_phys_reg",
                    [PhysRegId().to_dict()] * (P.MaxWidth * P.MaxDestRegs),
                )
            ],
            fl_alloc_empty=d.get("fl_alloc_empty", [False] * P.NumRegClasses),
        )
