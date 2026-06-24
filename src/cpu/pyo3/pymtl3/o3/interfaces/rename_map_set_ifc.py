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
class RenameMapSetReq:
    """Vectorized Rename -> RenameMap setEntry request for squash recovery
    (Section 3.3.1).

    One set slot per (squash instruction, dest register) pair, flattened
    over SquashWidth * MaxDestRegs entries.
    """

    set_req_valid: List[bool] = field(
        default_factory=lambda: [False] * (P.SquashWidth * P.MaxDestRegs)
    )
    set_arch_reg: List[RegId] = field(
        default_factory=lambda: [
            RegId() for _ in range(P.SquashWidth * P.MaxDestRegs)
        ]
    )
    set_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [
            PhysRegId() for _ in range(P.SquashWidth * P.MaxDestRegs)
        ]
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "set_req_valid": [bool(v) for v in self.set_req_valid],
            "set_arch_reg": [r.to_dict() for r in self.set_arch_reg],
            "set_phys_reg": [r.to_dict() for r in self.set_phys_reg],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapSetReq":
        return cls(
            set_req_valid=d.get(
                "set_req_valid",
                [False] * (P.SquashWidth * P.MaxDestRegs),
            ),
            set_arch_reg=[
                RegId.from_dict(r)
                for r in d.get(
                    "set_arch_reg",
                    [RegId().to_dict()] * (P.SquashWidth * P.MaxDestRegs),
                )
            ],
            set_phys_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "set_phys_reg",
                    [PhysRegId().to_dict()] * (P.SquashWidth * P.MaxDestRegs),
                )
            ],
        )


@dataclass
class RenameMapSetResp:
    """Vectorized Rename -> RenameMap setEntry response for squash recovery
    (Section 3.3.1).

    One done flag per (squash instruction, dest register) pair, flattened
    over SquashWidth * MaxDestRegs entries.
    """

    set_resp_done: List[bool] = field(
        default_factory=lambda: [False] * (P.SquashWidth * P.MaxDestRegs)
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "set_resp_done": [bool(v) for v in self.set_resp_done],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapSetResp":
        return cls(
            set_resp_done=d.get(
                "set_resp_done",
                [False] * (P.SquashWidth * P.MaxDestRegs),
            ),
        )
