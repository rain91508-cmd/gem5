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
from .types import PhysRegId, RegId


@dataclass
class RenameScoreboardQueryReq:
    """Vectorized Scoreboard source-readiness query request (spec
    Rename_Block_Spec.md Section 1.5).

    One slot per source register across the rename bundle
    (MaxWidth * MaxSrcRegs slots). A source query must see a same-cycle
    ``sb_unset`` from an earlier instruction in the bundle as not ready
    (intra-bundle unset->query bypass).
    """

    sb_query_valid: List[bool] = field(
        default_factory=lambda: [False] * (P.MaxWidth * P.MaxSrcRegs)
    )
    sb_query_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [
            PhysRegId() for _ in range(P.MaxWidth * P.MaxSrcRegs)
        ]
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sb_query_valid": [bool(v) for v in self.sb_query_valid],
            "sb_query_phys_reg": [
                r.to_dict() for r in self.sb_query_phys_reg
            ],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameScoreboardQueryReq":
        return cls(
            sb_query_valid=d.get(
                "sb_query_valid", [False] * (P.MaxWidth * P.MaxSrcRegs)
            ),
            sb_query_phys_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "sb_query_phys_reg",
                    [PhysRegId().to_dict()]
                    * (P.MaxWidth * P.MaxSrcRegs),
                )
            ],
        )


@dataclass
class RenameScoreboardQueryResp:
    """Vectorized Scoreboard query response (spec Rename_Block_Spec.md
    Section 1.5).

    Ready flag per queried source register.
    """

    sb_query_ready: List[bool] = field(
        default_factory=lambda: [False] * (P.MaxWidth * P.MaxSrcRegs)
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sb_query_ready": [bool(v) for v in self.sb_query_ready],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameScoreboardQueryResp":
        return cls(
            sb_query_ready=d.get(
                "sb_query_ready", [False] * (P.MaxWidth * P.MaxSrcRegs)
            ),
        )


@dataclass
class RenameScoreboardUnsetReq:
    """Vectorized Scoreboard unset request (spec Rename_Block_Spec.md
    Section 1.5).

    Marks a newly allocated destination register busy. One slot per
    destination register across the rename bundle
    (MaxWidth * MaxDestRegs slots).
    """

    sb_unset_valid: List[bool] = field(
        default_factory=lambda: [False] * (P.MaxWidth * P.MaxDestRegs)
    )
    sb_unset_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [
            PhysRegId() for _ in range(P.MaxWidth * P.MaxDestRegs)
        ]
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sb_unset_valid": [bool(v) for v in self.sb_unset_valid],
            "sb_unset_phys_reg": [
                r.to_dict() for r in self.sb_unset_phys_reg
            ],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameScoreboardUnsetReq":
        return cls(
            sb_unset_valid=d.get(
                "sb_unset_valid", [False] * (P.MaxWidth * P.MaxDestRegs)
            ),
            sb_unset_phys_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "sb_unset_phys_reg",
                    [PhysRegId().to_dict()]
                    * (P.MaxWidth * P.MaxDestRegs),
                )
            ],
        )


@dataclass
class RenameScoreboardSetReq:
    """Vectorized Scoreboard set request (spec Rename_Block_Spec.md
    Section 1.5).

    Marks a squashed destination register ready during the squash walk.
    One slot per destination register across the squash width
    (SquashWidth * MaxDestRegs slots).
    """

    sq_sb_set_valid: List[bool] = field(
        default_factory=lambda: [False] * (P.SquashWidth * P.MaxDestRegs)
    )
    sq_sb_set_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [
            PhysRegId() for _ in range(P.SquashWidth * P.MaxDestRegs)
        ]
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sq_sb_set_valid": [bool(v) for v in self.sq_sb_set_valid],
            "sq_sb_set_phys_reg": [
                r.to_dict() for r in self.sq_sb_set_phys_reg
            ],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameScoreboardSetReq":
        return cls(
            sq_sb_set_valid=d.get(
                "sq_sb_set_valid",
                [False] * (P.SquashWidth * P.MaxDestRegs),
            ),
            sq_sb_set_phys_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "sq_sb_set_phys_reg",
                    [PhysRegId().to_dict()]
                    * (P.SquashWidth * P.MaxDestRegs),
                )
            ],
        )
