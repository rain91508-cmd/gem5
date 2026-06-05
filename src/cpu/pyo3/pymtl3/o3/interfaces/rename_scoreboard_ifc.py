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
class RenameScoreboardUnsetReq:
    """Rename <-> Scoreboard unset request (Section 3.3.3)"""

    sb_unset_req_valid: bool = False
    sb_unset_phys_reg: PhysRegId = field(default_factory=PhysRegId)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sb_unset_req_valid": bool(self.sb_unset_req_valid),
            "sb_unset_phys_reg": self.sb_unset_phys_reg.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameScoreboardUnsetReq":
        return cls(
            sb_unset_req_valid=d.get("sb_unset_req_valid", False),
            sb_unset_phys_reg=PhysRegId.from_dict(
                d.get("sb_unset_phys_reg", PhysRegId().to_dict())
            ),
        )


@dataclass
class RenameScoreboardQueryReq:
    """Rename <-> Scoreboard query request (Section 3.3.3)"""

    sb_rename_query_valid: bool = False
    sb_rename_query_phys_reg: PhysRegId = field(default_factory=PhysRegId)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sb_rename_query_valid": bool(self.sb_rename_query_valid),
            "sb_rename_query_phys_reg": self.sb_rename_query_phys_reg.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameScoreboardQueryReq":
        return cls(
            sb_rename_query_valid=d.get("sb_rename_query_valid", False),
            sb_rename_query_phys_reg=PhysRegId.from_dict(
                d.get("sb_rename_query_phys_reg", PhysRegId().to_dict())
            ),
        )


@dataclass
class RenameScoreboardQueryResp:
    """Rename <-> Scoreboard query response (Section 3.3.3)"""

    sb_rename_query_ready: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sb_rename_query_ready": bool(self.sb_rename_query_ready),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameScoreboardQueryResp":
        return cls(
            sb_rename_query_ready=d.get("sb_rename_query_ready", False),
        )


@dataclass
class RenameScoreboardSetReq:
    """Rename <-> Scoreboard set request (Section 3.3.3)"""

    sb_set_req_valid: bool = False
    sb_set_phys_reg: PhysRegId = field(default_factory=PhysRegId)
    sq_sb_set_req_valid: bool = False
    sq_sb_set_phys_reg: PhysRegId = field(default_factory=PhysRegId)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sb_set_req_valid": bool(self.sb_set_req_valid),
            "sb_set_phys_reg": self.sb_set_phys_reg.to_dict(),
            "sq_sb_set_req_valid": bool(self.sq_sb_set_req_valid),
            "sq_sb_set_phys_reg": self.sq_sb_set_phys_reg.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameScoreboardSetReq":
        return cls(
            sb_set_req_valid=d.get("sb_set_req_valid", False),
            sb_set_phys_reg=PhysRegId.from_dict(
                d.get("sb_set_phys_reg", PhysRegId().to_dict())
            ),
            sq_sb_set_req_valid=d.get("sq_sb_set_req_valid", False),
            sq_sb_set_phys_reg=PhysRegId.from_dict(
                d.get("sq_sb_set_phys_reg", PhysRegId().to_dict())
            ),
        )
