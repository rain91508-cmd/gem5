from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Any,
    Dict,
    List,
    Optional,
)

from ..params import O3Params as P
from .rename_types import RenameInstRecord
from .types import PhysRegId, RegId


@dataclass
class RenameToIEWReq:
    """Rename -> IEW request (spec Rename_Block_Spec.md Section 1.2).

    Registered (1-cycle) interface forwarding renamed instructions to the
    execution subsystem. ``ri_insts`` carries DynInstRename payloads as
    dicts (or ``None`` for unused slots) across the rename bundle.
    """

    ri_valid: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    ri_insts: List[Optional[RenameInstRecord]] = field(
        default_factory=lambda: [None] * P.MaxWidth
    )
    ri_size: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ri_valid": [bool(v) for v in self.ri_valid],
            "ri_insts": [
                d.to_dict() if d is not None else None
                for d in self.ri_insts
            ],
            "ri_size": self.ri_size,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameToIEWReq":
        return cls(
            ri_valid=d.get("ri_valid", [False] * P.MaxWidth),
            ri_insts=[
                RenameInstRecord.from_dict(x) if x is not None else None
                for x in d.get("ri_insts", [None] * P.MaxWidth)
            ],
            ri_size=d.get("ri_size", 0),
        )
