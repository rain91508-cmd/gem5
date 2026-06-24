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
class RenameCommitFIPWriteReq:
    """Rename -> Commit freeingInProgress write request (spec
    Rename_Block_Spec.md Section 1.8).

    During squash recovery, Rename writes squashed physical registers into
    Commit's ``freeingInProgress`` buffer. Commit drains the buffer to the
    FreeList after the squash completes. One slot per destination register
    across the squash width (SquashWidth * MaxDestRegs slots).
    """

    cmt_fip_write_valid: List[bool] = field(
        default_factory=lambda: [False] * (P.SquashWidth * P.MaxDestRegs)
    )
    cmt_fip_write_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [
            PhysRegId() for _ in range(P.SquashWidth * P.MaxDestRegs)
        ]
    )
    cmt_fip_write_thread: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cmt_fip_write_valid": [
                bool(v) for v in self.cmt_fip_write_valid
            ],
            "cmt_fip_write_phys_reg": [
                r.to_dict() for r in self.cmt_fip_write_phys_reg
            ],
            "cmt_fip_write_thread": self.cmt_fip_write_thread,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameCommitFIPWriteReq":
        return cls(
            cmt_fip_write_valid=d.get(
                "cmt_fip_write_valid",
                [False] * (P.SquashWidth * P.MaxDestRegs),
            ),
            cmt_fip_write_phys_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "cmt_fip_write_phys_reg",
                    [PhysRegId().to_dict()]
                    * (P.SquashWidth * P.MaxDestRegs),
                )
            ],
            cmt_fip_write_thread=d.get("cmt_fip_write_thread", 0),
        )


@dataclass
class RenameCommitFIPWriteResp:
    """Commit -> Rename freeingInProgress write response (spec
    Rename_Block_Spec.md Section 1.8).

    ``cmt_fip_full`` indicates the FIP buffer is full; Rename must stall
    the squash walk while it is asserted.
    """

    cmt_fip_full: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cmt_fip_full": bool(self.cmt_fip_full),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameCommitFIPWriteResp":
        return cls(
            cmt_fip_full=d.get("cmt_fip_full", False),
        )
