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
class RenameRenameMapReq:
    """Rename <-> RenameMap request (Section 3.3.1)"""

    rmap_rename_req_valid: bool = False
    rmap_rename_arch_reg: RegId = field(default_factory=RegId)
    rmap_lookup_req_valid: bool = False
    rmap_lookup_arch_reg: RegId = field(default_factory=RegId)
    rmap_set_req_valid: bool = False
    rmap_set_arch_reg: RegId = field(default_factory=RegId)
    rmap_set_phys_reg: PhysRegId = field(default_factory=PhysRegId)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rmap_rename_req_valid": bool(self.rmap_rename_req_valid),
            "rmap_rename_arch_reg": self.rmap_rename_arch_reg.to_dict(),
            "rmap_lookup_req_valid": bool(self.rmap_lookup_req_valid),
            "rmap_lookup_arch_reg": self.rmap_lookup_arch_reg.to_dict(),
            "rmap_set_req_valid": bool(self.rmap_set_req_valid),
            "rmap_set_arch_reg": self.rmap_set_arch_reg.to_dict(),
            "rmap_set_phys_reg": self.rmap_set_phys_reg.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameRenameMapReq":
        return cls(
            rmap_rename_req_valid=d.get("rmap_rename_req_valid", False),
            rmap_rename_arch_reg=RegId.from_dict(
                d.get("rmap_rename_arch_reg", RegId().to_dict())
            ),
            rmap_lookup_req_valid=d.get("rmap_lookup_req_valid", False),
            rmap_lookup_arch_reg=RegId.from_dict(
                d.get("rmap_lookup_arch_reg", RegId().to_dict())
            ),
            rmap_set_req_valid=d.get("rmap_set_req_valid", False),
            rmap_set_arch_reg=RegId.from_dict(
                d.get("rmap_set_arch_reg", RegId().to_dict())
            ),
            rmap_set_phys_reg=PhysRegId.from_dict(
                d.get("rmap_set_phys_reg", PhysRegId().to_dict())
            ),
        )


@dataclass
class RenameRenameMapResp:
    """Rename <-> RenameMap response (Section 3.3.1)"""

    rmap_rename_resp_valid: bool = False
    rmap_rename_new_phys_reg: PhysRegId = field(default_factory=PhysRegId)
    rmap_rename_prev_phys_reg: PhysRegId = field(default_factory=PhysRegId)
    rmap_lookup_resp_valid: bool = False
    rmap_lookup_phys_reg: PhysRegId = field(default_factory=PhysRegId)
    rmap_set_resp_done: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rmap_rename_resp_valid": bool(self.rmap_rename_resp_valid),
            "rmap_rename_new_phys_reg": self.rmap_rename_new_phys_reg.to_dict(),
            "rmap_rename_prev_phys_reg": self.rmap_rename_prev_phys_reg.to_dict(),
            "rmap_lookup_resp_valid": bool(self.rmap_lookup_resp_valid),
            "rmap_lookup_phys_reg": self.rmap_lookup_phys_reg.to_dict(),
            "rmap_set_resp_done": bool(self.rmap_set_resp_done),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameRenameMapResp":
        return cls(
            rmap_rename_resp_valid=d.get("rmap_rename_resp_valid", False),
            rmap_rename_new_phys_reg=PhysRegId.from_dict(
                d.get("rmap_rename_new_phys_reg", PhysRegId().to_dict())
            ),
            rmap_rename_prev_phys_reg=PhysRegId.from_dict(
                d.get("rmap_rename_prev_phys_reg", PhysRegId().to_dict())
            ),
            rmap_lookup_resp_valid=d.get("rmap_lookup_resp_valid", False),
            rmap_lookup_phys_reg=PhysRegId.from_dict(
                d.get("rmap_lookup_phys_reg", PhysRegId().to_dict())
            ),
            rmap_set_resp_done=d.get("rmap_set_resp_done", False),
        )
