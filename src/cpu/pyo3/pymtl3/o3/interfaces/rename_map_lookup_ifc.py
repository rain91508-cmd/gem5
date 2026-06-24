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
class RenameMapLookupReq:
    """Vectorized Rename -> RenameMap lookup request (Section 3.3.1).

    One lookup slot per (instruction, source register) pair, flattened
    over MaxWidth * MaxSrcRegs entries.
    """

    lookup_req_valid: List[bool] = field(
        default_factory=lambda: [False] * (P.MaxWidth * P.MaxSrcRegs)
    )
    lookup_arch_reg: List[RegId] = field(
        default_factory=lambda: [
            RegId() for _ in range(P.MaxWidth * P.MaxSrcRegs)
        ]
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "lookup_req_valid": [bool(v) for v in self.lookup_req_valid],
            "lookup_arch_reg": [r.to_dict() for r in self.lookup_arch_reg],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapLookupReq":
        return cls(
            lookup_req_valid=d.get(
                "lookup_req_valid",
                [False] * (P.MaxWidth * P.MaxSrcRegs),
            ),
            lookup_arch_reg=[
                RegId.from_dict(r)
                for r in d.get(
                    "lookup_arch_reg",
                    [RegId().to_dict()] * (P.MaxWidth * P.MaxSrcRegs),
                )
            ],
        )


@dataclass
class RenameMapLookupResp:
    """Vectorized Rename -> RenameMap lookup response (Section 3.3.1).

    One response slot per (instruction, source register) pair, flattened
    over MaxWidth * MaxSrcRegs entries.
    """

    lookup_resp_valid: List[bool] = field(
        default_factory=lambda: [False] * (P.MaxWidth * P.MaxSrcRegs)
    )
    lookup_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [
            PhysRegId() for _ in range(P.MaxWidth * P.MaxSrcRegs)
        ]
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "lookup_resp_valid": [bool(v) for v in self.lookup_resp_valid],
            "lookup_phys_reg": [r.to_dict() for r in self.lookup_phys_reg],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapLookupResp":
        return cls(
            lookup_resp_valid=d.get(
                "lookup_resp_valid",
                [False] * (P.MaxWidth * P.MaxSrcRegs),
            ),
            lookup_phys_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "lookup_phys_reg",
                    [PhysRegId().to_dict()] * (P.MaxWidth * P.MaxSrcRegs),
                )
            ],
        )
