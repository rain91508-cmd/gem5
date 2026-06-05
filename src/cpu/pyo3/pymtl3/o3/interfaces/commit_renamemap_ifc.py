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
class CommitRenameMapReq:
    """Commit <-> RenameMap request (Section 3.3.13)"""

    cmt_map_set_req_valid: bool = False
    cmt_map_arch_reg: RegId = field(default_factory=RegId)
    cmt_map_phys_reg: PhysRegId = field(default_factory=PhysRegId)
    cmt_map_is_commit: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cmt_map_set_req_valid": bool(self.cmt_map_set_req_valid),
            "cmt_map_arch_reg": self.cmt_map_arch_reg.to_dict(),
            "cmt_map_phys_reg": self.cmt_map_phys_reg.to_dict(),
            "cmt_map_is_commit": bool(self.cmt_map_is_commit),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CommitRenameMapReq":
        return cls(
            cmt_map_set_req_valid=d.get("cmt_map_set_req_valid", False),
            cmt_map_arch_reg=RegId.from_dict(
                d.get("cmt_map_arch_reg", RegId().to_dict())
            ),
            cmt_map_phys_reg=PhysRegId.from_dict(
                d.get("cmt_map_phys_reg", PhysRegId().to_dict())
            ),
            cmt_map_is_commit=d.get("cmt_map_is_commit", False),
        )


@dataclass
class CommitRenameMapResp:
    """Commit <-> RenameMap response (Section 3.3.13)"""

    cmt_map_set_ack: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cmt_map_set_ack": bool(self.cmt_map_set_ack),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CommitRenameMapResp":
        return cls(
            cmt_map_set_ack=d.get("cmt_map_set_ack", False),
        )
