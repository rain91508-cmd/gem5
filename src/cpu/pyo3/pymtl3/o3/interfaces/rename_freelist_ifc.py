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

    fl_alloc_req_valid: bool = False
    fl_alloc_reg_class: int = 0
    fl_free_req_valid: bool = False
    fl_free_phys_reg: PhysRegId = field(default_factory=PhysRegId)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fl_alloc_req_valid": bool(self.fl_alloc_req_valid),
            "fl_alloc_reg_class": self.fl_alloc_reg_class,
            "fl_free_req_valid": bool(self.fl_free_req_valid),
            "fl_free_phys_reg": self.fl_free_phys_reg.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameFreeListReq":
        return cls(
            fl_alloc_req_valid=d.get("fl_alloc_req_valid", False),
            fl_alloc_reg_class=d.get("fl_alloc_reg_class", 0),
            fl_free_req_valid=d.get("fl_free_req_valid", False),
            fl_free_phys_reg=PhysRegId.from_dict(
                d.get("fl_free_phys_reg", PhysRegId().to_dict())
            ),
        )


@dataclass
class RenameFreeListResp:
    """Rename <-> FreeList response (Section 3.3.2)"""

    fl_alloc_resp_valid: bool = False
    fl_alloc_phys_reg: PhysRegId = field(default_factory=PhysRegId)
    fl_alloc_empty: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fl_alloc_resp_valid": bool(self.fl_alloc_resp_valid),
            "fl_alloc_phys_reg": self.fl_alloc_phys_reg.to_dict(),
            "fl_alloc_empty": bool(self.fl_alloc_empty),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameFreeListResp":
        return cls(
            fl_alloc_resp_valid=d.get("fl_alloc_resp_valid", False),
            fl_alloc_phys_reg=PhysRegId.from_dict(
                d.get("fl_alloc_phys_reg", PhysRegId().to_dict())
            ),
            fl_alloc_empty=d.get("fl_alloc_empty", False),
        )
