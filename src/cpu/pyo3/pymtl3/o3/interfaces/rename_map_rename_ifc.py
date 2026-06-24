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
    PhysRegId,
    RegId,
    _u48,
    _u64,
)


@dataclass
class RenameMapRenameReq:
    """Vectorized Rename -> RenameMap rename request (Section 3.3.1).

    One rename slot per (instruction, dest register) pair, flattened
    over MaxWidth * MaxDestRegs entries.
    """

    rename_req_valid: List[bool] = field(
        default_factory=lambda: [False] * (P.MaxWidth * P.MaxDestRegs)
    )
    rename_arch_reg: List[RegId] = field(
        default_factory=lambda: [
            RegId() for _ in range(P.MaxWidth * P.MaxDestRegs)
        ]
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rename_req_valid": [bool(v) for v in self.rename_req_valid],
            "rename_arch_reg": [r.to_dict() for r in self.rename_arch_reg],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapRenameReq":
        return cls(
            rename_req_valid=d.get(
                "rename_req_valid",
                [False] * (P.MaxWidth * P.MaxDestRegs),
            ),
            rename_arch_reg=[
                RegId.from_dict(r)
                for r in d.get(
                    "rename_arch_reg",
                    [RegId().to_dict()] * (P.MaxWidth * P.MaxDestRegs),
                )
            ],
        )


@dataclass
class RenameMapRenameResp:
    """Vectorized Rename -> RenameMap rename response (Section 3.3.1).

    Returns the newly allocated physical register and the previous
    physical mapping for each (instruction, dest register) pair,
    flattened over MaxWidth * MaxDestRegs entries.
    """

    rename_resp_valid: List[bool] = field(
        default_factory=lambda: [False] * (P.MaxWidth * P.MaxDestRegs)
    )
    rename_new_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [
            PhysRegId() for _ in range(P.MaxWidth * P.MaxDestRegs)
        ]
    )
    rename_prev_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [
            PhysRegId() for _ in range(P.MaxWidth * P.MaxDestRegs)
        ]
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rename_resp_valid": [bool(v) for v in self.rename_resp_valid],
            "rename_new_phys_reg": [
                r.to_dict() for r in self.rename_new_phys_reg
            ],
            "rename_prev_phys_reg": [
                r.to_dict() for r in self.rename_prev_phys_reg
            ],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapRenameResp":
        return cls(
            rename_resp_valid=d.get(
                "rename_resp_valid",
                [False] * (P.MaxWidth * P.MaxDestRegs),
            ),
            rename_new_phys_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "rename_new_phys_reg",
                    [PhysRegId().to_dict()] * (P.MaxWidth * P.MaxDestRegs),
                )
            ],
            rename_prev_phys_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "rename_prev_phys_reg",
                    [PhysRegId().to_dict()] * (P.MaxWidth * P.MaxDestRegs),
                )
            ],
        )
